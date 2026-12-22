//! The roads a simulation runs on: nodes, the links between them, their lanes
//! and which lane leads to which.
//!
//! Nodes and links refer to one another by ID. Either can also have a unique
//! name, a label for people. Trips can use a node's name in place of its ID.
//! Terms follow docs/words-that-matter.md. A network never changes once built.
use crate::{LinkId, NetworkId, NodeId};
use citiesspire_id::{Id, Kind};
use citiesspire_traffic_trip::is_token;
use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::Display,
};

/// A place where links start, end or meet. Trips start and end at nodes.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Node {
    pub id: NodeId,
    /// No other node in the network has this name.
    pub name: Option<String>,
}

impl Node {
    /// A node of a map written by hand, with the ID its name first gave it.
    /// See [`NodeId::named`].
    pub fn named(map: &str, name: &str) -> Self {
        Self {
            id: NodeId::named(map, name),
            name: Some(name.into()),
        }
    }

    /// What to call this node when people read about it.
    pub fn label(&self) -> String {
        label(self.id, &self.name)
    }
}

/// One lane of a link. Lane 1 is at the driver's left.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Lane {
    pub number: u8,
}

impl Lane {
    /// Lanes 1 through `count`, for a link that describes nothing else about them.
    pub fn numbered(count: u8) -> Vec<Self> {
        (1..=count).map(|number| Self { number }).collect()
    }
}

/// One stretch of road in one direction, from one node to another.
/// A two-way street is two links.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Link {
    pub id: LinkId,
    /// No other link in the network has this name.
    pub name: Option<String>,
    pub from: NodeId,
    pub to: NodeId,
    pub length_mm: i32,
    /// Ordered from the driver's left, starting at lane 1.
    pub lanes: Vec<Lane>,
}

impl Link {
    /// What to call this link when people read about it.
    pub fn label(&self) -> String {
        label(self.id, &self.name)
    }
}

/// The name if there is one, or else the ID.
fn label(id: impl Display, name: &Option<String>) -> String {
    name.clone().unwrap_or_else(|| id.to_string())
}

/// Where a vehicle leaving one lane may go next, across the node that ends its
/// link. Lanes without a connection lead out of the network.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Connection {
    pub from_link: LinkId,
    pub from_lane: u8,
    pub to_link: LinkId,
    pub to_lane: u8,
}

/// A validated, read-only road network. Any number of runs can share one.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RoadNetwork {
    id: NetworkId,
    nodes: Vec<Node>,
    links: Vec<Link>,
    connections: Vec<Connection>,
}

/// Refuse a name or an ID that two things share, and a name that a trip or a
/// file could not carry.
fn distinct<'a, K: Kind>(
    things: impl Iterator<Item = (Id<K>, &'a Option<String>)>,
) -> Result<(), String> {
    let (mut ids, mut names) = (BTreeSet::new(), BTreeSet::new());
    let kind = K::PREFIX;
    for (id, name) in things {
        if !ids.insert(id) {
            return Err(format!("Two {kind}s have the ID {id}"));
        }
        let Some(name) = name else { continue };
        // Text that reads as an ID would be taken for one.
        if !is_token(name) || name.parse::<Id<K>>().is_ok() {
            return Err(format!("Invalid {kind} name {name:?}"));
        }
        if !names.insert(name) {
            return Err(format!("Two {kind}s are named {name}"));
        }
    }
    Ok(())
}

impl RoadNetwork {
    /// Links that do not lead into one another.
    pub fn new(nodes: Vec<Node>, links: Vec<Link>) -> Result<Self, String> {
        Self::connected(nodes, links, Vec::new())
    }

    /// Check the roads and fix their order by ID. Neither the order in which a
    /// caller lists them nor their names can then affect traffic.
    pub fn connected(
        mut nodes: Vec<Node>,
        mut links: Vec<Link>,
        mut connections: Vec<Connection>,
    ) -> Result<Self, String> {
        nodes.sort_unstable_by_key(|node| node.id);
        links.sort_unstable_by_key(|link| link.id);
        connections.sort_unstable();
        distinct(nodes.iter().map(|n| (n.id, &n.name)))?;
        distinct(links.iter().map(|l| (l.id, &l.name)))?;
        let known: BTreeSet<_> = nodes.iter().map(|node| node.id).collect();
        for link in &links {
            let name = link.label();
            for end in [link.from, link.to] {
                if !known.contains(&end) {
                    return Err(format!("Link {name} uses unknown {end}"));
                }
            }
            if link.length_mm <= 0 {
                return Err(format!("Link {name} needs a positive length"));
            }
            let numbers = link.lanes.iter().map(|lane| usize::from(lane.number));
            if link.lanes.is_empty() || !numbers.eq(1..=link.lanes.len()) {
                return Err(format!("Link {name} needs lanes numbered in order from 1"));
            }
        }
        let by_id: BTreeMap<_, _> = links.iter().map(|link| (link.id, link)).collect();
        for (i, c) in connections.iter().enumerate() {
            let find = |link: LinkId, lane: u8| {
                let link = by_id
                    .get(&link)
                    .ok_or(format!("A connection uses unknown {link}"))?;
                if !link.lanes.iter().any(|l| l.number == lane) {
                    return Err(format!("Link {} has no lane {lane}", link.label()));
                }
                Ok(link)
            };
            let (from, to) = (find(c.from_link, c.from_lane)?, find(c.to_link, c.to_lane)?);
            let name = format!(
                "{} lane {} to {} lane {}",
                from.label(),
                c.from_lane,
                to.label(),
                c.to_lane
            );
            if i > 0 && connections[i - 1] == *c {
                return Err(format!("Duplicate connection {name}"));
            }
            if from.to != to.from {
                return Err(format!("Connection {name} does not meet at a node"));
            }
        }
        // The same network always has the same ID, whichever run, seed or
        // process built it.
        let content = json!([
            "road-network-v2",
            nodes.iter().map(|n| (n.id, &n.name)).collect::<Vec<_>>(),
            links
                .iter()
                .map(|l| {
                    let lanes: Vec<_> = l.lanes.iter().map(|lane| lane.number).collect();
                    json!([l.id, l.name, l.from, l.to, l.length_mm, lanes])
                })
                .collect::<Vec<_>>(),
            connections
                .iter()
                .map(|c| (c.from_link, c.from_lane, c.to_link, c.to_lane))
                .collect::<Vec<_>>()
        ]);
        Ok(Self {
            id: NetworkId::of(content.to_string().as_bytes()),
            nodes,
            links,
            connections,
        })
    }

    /// Stands for the exact contents, names included.
    pub fn id(&self) -> NetworkId {
        self.id
    }

    /// Nodes in ID order.
    pub fn nodes(&self) -> &[Node] {
        &self.nodes
    }

    /// Links in ID order.
    pub fn links(&self) -> &[Link] {
        &self.links
    }

    /// Connections by the lane they leave, then the lane they enter.
    pub fn connections(&self) -> &[Connection] {
        &self.connections
    }
}
