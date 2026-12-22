//! The roads a simulation runs on: nodes, the links between them, their lanes
//! and which lane leads to which.
//! Terms follow docs/words-that-matter.md. A network never changes once built.
use crate::identity::digest_uuid;
use citiesspire_traffic_trip::is_token;
use serde_json::json;
use std::collections::BTreeSet;

/// A place where links start, end or meet. Trips name nodes as their endpoints.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Node {
    pub key: String,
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
    pub key: String,
    pub from: String,
    pub to: String,
    pub length_mm: i32,
    /// Ordered from the driver's left, starting at lane 1.
    pub lanes: Vec<Lane>,
}

/// Where a vehicle leaving one lane may go next, across the node that ends its
/// link. Lanes without a connection lead out of the network.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Connection {
    pub from_link: String,
    pub from_lane: u8,
    pub to_link: String,
    pub to_lane: u8,
}

/// A validated, read-only road network. Any number of runs can share one.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RoadNetwork {
    id: String,
    nodes: Vec<Node>,
    links: Vec<Link>,
    connections: Vec<Connection>,
}

impl RoadNetwork {
    /// Links that do not lead into one another.
    pub fn new(nodes: Vec<Node>, links: Vec<Link>) -> Result<Self, String> {
        Self::connected(nodes, links, Vec::new())
    }

    /// Check the roads and fix their order by key, so the order in which a
    /// caller lists them cannot matter.
    pub fn connected(
        mut nodes: Vec<Node>,
        mut links: Vec<Link>,
        mut connections: Vec<Connection>,
    ) -> Result<Self, String> {
        nodes.sort_unstable_by(|a, b| a.key.cmp(&b.key));
        links.sort_unstable_by(|a, b| a.key.cmp(&b.key));
        let mut known = BTreeSet::new();
        for node in &nodes {
            if !is_token(&node.key) {
                return Err(format!("Invalid node key {:?}", node.key));
            }
            if !known.insert(node.key.as_str()) {
                return Err(format!("Duplicate node {}", node.key));
            }
        }
        for (i, link) in links.iter().enumerate() {
            let key = &link.key;
            if !is_token(key) {
                return Err(format!("Invalid link key {key:?}"));
            }
            if i > 0 && links[i - 1].key == *key {
                return Err(format!("Duplicate link {key}"));
            }
            for end in [&link.from, &link.to] {
                if !known.contains(end.as_str()) {
                    return Err(format!("Link {key} uses unknown node {end:?}"));
                }
            }
            if link.length_mm <= 0 {
                return Err(format!("Link {key} needs a positive length"));
            }
            if link.lanes.is_empty()
                || !link
                    .lanes
                    .iter()
                    .map(|lane| usize::from(lane.number))
                    .eq(1..=link.lanes.len())
            {
                return Err(format!("Link {key} needs lanes numbered in order from 1"));
            }
        }
        connections.sort_unstable();
        for (i, c) in connections.iter().enumerate() {
            let name = format!(
                "{} lane {} to {} lane {}",
                c.from_link, c.from_lane, c.to_link, c.to_lane
            );
            if i > 0 && connections[i - 1] == *c {
                return Err(format!("Duplicate connection {name}"));
            }
            let find = |key: &str, number: u8| {
                let link = &links[links.binary_search_by(|l| l.key.as_str().cmp(key)).ok()?];
                link.lanes
                    .iter()
                    .any(|l| l.number == number)
                    .then_some(link)
            };
            let (Some(from), Some(to)) =
                (find(&c.from_link, c.from_lane), find(&c.to_link, c.to_lane))
            else {
                return Err(format!("Connection {name} uses an unknown lane"));
            };
            if from.to != to.from {
                return Err(format!("Connection {name} does not meet at a node"));
            }
        }
        // Derived from the roads alone: the same network always has the same
        // ID, whichever run, seed or process built it.
        let mut content = json!([
            "road-network-v1",
            nodes.iter().map(|n| &n.key).collect::<Vec<_>>(),
            links
                .iter()
                .map(|l| {
                    let lanes: Vec<_> = l.lanes.iter().map(|lane| lane.number).collect();
                    json!([l.key, l.from, l.to, l.length_mm, lanes])
                })
                .collect::<Vec<_>>()
        ]);
        if let Some(parts) = content.as_array_mut().filter(|_| !connections.is_empty()) {
            parts.push(json!(
                connections
                    .iter()
                    .map(|c| (&c.from_link, c.from_lane, &c.to_link, c.to_lane))
                    .collect::<Vec<_>>()
            ));
        }
        Ok(Self {
            id: format!("network_{}", digest_uuid(content.to_string().as_bytes())),
            nodes,
            links,
            connections,
        })
    }

    /// `network_` and a UUID derived from the roads themselves.
    pub fn id(&self) -> &str {
        &self.id
    }

    /// Nodes in key order.
    pub fn nodes(&self) -> &[Node] {
        &self.nodes
    }

    /// Links in key order.
    pub fn links(&self) -> &[Link] {
        &self.links
    }

    /// Connections by the lane they leave, then the lane they enter.
    pub fn connections(&self) -> &[Connection] {
        &self.connections
    }
}
