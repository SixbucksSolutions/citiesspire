//! The whole Bay Bridge as one client of the traffic simulation: one road
//! network, one run and one clock for both directions. The scenario supplies
//! geometry, trips, metering rates and who may pass, then translates what the
//! run reports into the slots and section indices of the original records.
use super::{Batch, Counts, Network, STEPS};
use crate::workday::{self, DemandEvent};
pub(super) use citiesspire_traffic_sim::traffic::{Decision, Event, LaneChange, Pass, Pose};
use citiesspire_traffic_sim::{
    Connection, Gate, Lane, Link, LinkId, Node, NodeId, Passing, RoadNetwork, RunRules,
    SimulationRun, admission::Status, traffic::Limit,
};
use std::{
    collections::{BTreeMap, BTreeSet},
    time::Instant,
};

#[cfg(test)]
pub(super) mod tests;

const SEED: i64 = 42;
/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = workday::WORLD;
/// Cars per hour through each side's shared entrance and exit, west then east.
const ENTRY_RATES: [u64; 2] = [10_800, 12_000];
const EXIT_RATES: [u64; 2] = [6_500, 7_500];

/// Who may overtake a slower truck in the #0119 comparison.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Policy {
    Mandatory,
    All,
    Mixed,
    Toggle(u32),
}

impl Policy {
    pub(super) fn allows(self, west: bool, slot: u32) -> bool {
        match self {
            Self::Mandatory => false,
            Self::All => true,
            Self::Mixed => slot.is_multiple_of(2),
            Self::Toggle(extra) => slot.is_multiple_of(2) || (west && slot == extra),
        }
    }
}

impl Policy {
    fn passing(self, trips: &[Vec<DemandEvent>; 2]) -> Passing {
        match self {
            Self::Mandatory => Passing::Nobody,
            Self::All => Passing::Everyone,
            Self::Mixed | Self::Toggle(_) => Passing::Only(
                trips
                    .iter()
                    .enumerate()
                    .flat_map(|(side, trips)| {
                        trips
                            .iter()
                            .filter(move |r| self.allows(side == 0, r.slot))
                            .map(move |r| workday::trip_key(side, r.slot))
                    })
                    .collect(),
            ),
        }
    }
}

/// Where a section sits in the network: its link and its lane there. The five
/// parallel deck sections of a part are the lanes of one link.
///
/// The deck keeps the inventory's D numbers. Eastbound D1 is at the driver's
/// left, as the glossary asks. Westbound D1 is at the driver's right. A driver
/// free to pass on either side takes the lower number, so renumbering the
/// westbound deck would change the accepted recordings.
fn place(key: &str) -> Result<(String, u8), String> {
    let Some((side, tail)) = key.split_once(".deck.D") else {
        return Ok((key.to_owned(), 1));
    };
    let (lane, part) = tail.split_once('.').ok_or("Invalid deck section")?;
    let lane = lane.parse().map_err(|_| "Invalid deck lane")?;
    Ok((format!("{side}.deck.{part}"), lane))
}

/// Both directions as one road network. Entries and exits keep the section
/// keys that trips already use as origins and destinations.
pub(super) fn road_network(nets: &[Network; 2]) -> Result<RoadNetwork, String> {
    let mut links = BTreeMap::<String, (i32, Vec<Lane>)>::new();
    let mut connections = BTreeSet::new();
    // Name each inner node after the first link that leaves it.
    let mut after = BTreeMap::<String, BTreeSet<String>>::new();
    for net in nets {
        for link in &net.links {
            let (key, number) = place(&link.key)?;
            let (length, lanes) = links.entry(key).or_insert((link.length, Vec::new()));
            if *length != link.length {
                return Err(format!("Uneven lanes at {}", link.key));
            }
            lanes.push(Lane { number });
        }
        for edge in net.paths.iter().flat_map(|path| path.windows(2)) {
            let (from_link, from_lane) = place(&net.links[edge[0]].key)?;
            let (to_link, to_lane) = place(&net.links[edge[1]].key)?;
            after
                .entry(from_link.clone())
                .or_default()
                .insert(to_link.clone());
            connections.insert(Connection {
                from_link: LinkId::named(MAP, &from_link),
                from_lane,
                to_link: LinkId::named(MAP, &to_link),
                to_lane,
            });
        }
    }
    let mut starts = BTreeMap::new();
    let mut ends = BTreeMap::new();
    for (from, onward) in &after {
        // Links that share any continuation meet at the same node.
        let mut meeting = onward.clone();
        while let Some(more) = after
            .values()
            .find(|other| !other.is_disjoint(&meeting) && !other.is_subset(&meeting))
        {
            meeting.extend(more.iter().cloned());
        }
        let node = format!("before.{}", meeting.first().ok_or("Missing continuation")?);
        for link in meeting {
            starts.insert(link, node.clone());
        }
        ends.insert(from.clone(), node);
    }
    let mut nodes = BTreeSet::new();
    let mut node = |name: &String| {
        nodes.insert(name.clone());
        NodeId::named(MAP, name)
    };
    let links: Vec<_> = links
        .into_iter()
        .map(|(key, (length_mm, mut lanes))| {
            lanes.sort_unstable_by_key(|lane| lane.number);
            Link {
                id: LinkId::named(MAP, &key),
                from: node(starts.get(&key).unwrap_or(&key)),
                to: node(ends.get(&key).unwrap_or(&key)),
                name: Some(key),
                length_mm,
                lanes,
            }
        })
        .collect();
    RoadNetwork::connected(
        nodes.iter().map(|name| Node::named(MAP, name)).collect(),
        links,
        connections.into_iter().collect(),
    )
}

fn gates(nets: &[Network; 2], rates: [u64; 2], end: fn(&[usize]) -> Option<&usize>) -> Vec<Gate> {
    nets.iter()
        .zip(rates)
        .map(|(net, cars_per_hour)| Gate {
            nodes: net
                .paths
                .iter()
                .filter_map(|path| end(path))
                .map(|&link| NodeId::named(MAP, &net.links[link].key))
                .collect(),
            cars_per_hour,
        })
        .collect()
}

#[derive(Default)]
struct Side {
    requested: usize,
    admitted: usize,
    arrived: usize,
    /// Position of each section in the original movement order.
    rank: Vec<usize>,
    /// Sections of a trip already entered, by slot.
    legs: Vec<u16>,
}

pub(super) struct Crossing<'a> {
    run: SimulationRun<'a>,
    nets: &'a [Network; 2],
    trips: &'a [Vec<DemandEvent>; 2],
    /// Direction and section of each lane of the network.
    sections: Vec<(usize, usize)>,
    /// Direction and slot of each vehicle number, once it has entered.
    slots: Vec<(usize, u32)>,
    sides: [Side; 2],
    watched: [Option<u32>; 2],
}

impl<'a> Crossing<'a> {
    pub fn new(
        roads: &'a RoadNetwork,
        nets: &'a [Network; 2],
        trips: &'a [Vec<DemandEvent>; 2],
        policy: Policy,
    ) -> Result<Self, String> {
        for (direction, trips) in workday::DIRECTIONS.iter().zip(trips) {
            if trips.iter().enumerate().any(|(i, r)| {
                r.direction != *direction
                    || usize::try_from(r.slot) != Ok(i)
                    || (i > 0 && trips[i - 1].second > r.second)
            }) {
                return Err(format!(
                    "Invalid {direction} workday trip order or direction"
                ));
            }
        }
        let all = || trips.iter().flatten();
        let kind = |r: &DemandEvent| if r.truck { "truck" } else { "car" }.to_owned();
        let rules = RunRules {
            world: workday::WORLD.into(),
            sources: [workday::SOURCE.into()].into(),
            vehicle_types: ["car".into(), "truck".into()].into(),
            // The original records already name every vehicle and driver.
            vehicles: all().map(|r| (r.vehicle, kind(r))).collect(),
            travelers: all().map(|r| r.driver).collect(),
            passing: policy.passing(trips),
            entry_gates: gates(nets, ENTRY_RATES, <[usize]>::first),
            exit_gates: gates(nets, EXIT_RATES, <[usize]>::last),
        };
        // A second use would only be refused when that trip comes due.
        let total = trips[0].len() + trips[1].len();
        if rules.vehicles.len() != total || rules.travelers.len() != total {
            return Err("Two bridge trips name the same vehicle or driver".into());
        }
        let mut run = SimulationRun::new(roads, rules, SEED)?;
        // Both ends of each route. Generated trips use IDs, not names.
        let ends = nets.each_ref().map(|net| {
            let node = |section: usize| NodeId::named(MAP, &net.links[section].key);
            let paths = net.paths.iter();
            paths
                .map(|path| [node(path[0]), node(path[path.len() - 1])])
                .collect::<Vec<_>>()
        });
        for (side, trips) in trips.iter().enumerate() {
            // A written-out trip is large. Hand over a few at a time.
            for some in trips.chunks(1_024) {
                let plan = some.iter().map(|r| {
                    let mut proposal = workday::assigned(nets, side, r)?;
                    let [origin, destination] = ends[side][nets[side].route(r.slot)];
                    proposal.trip.origin = origin.into();
                    proposal.trip.destination = destination.into();
                    Ok::<_, String>(proposal)
                });
                run.submit(plan.collect::<Result<Vec<_>, _>>()?)?;
            }
        }
        let mut index = BTreeMap::new();
        for (side, net) in nets.iter().enumerate() {
            for (section, link) in net.links.iter().enumerate() {
                let (link, lane) = place(&link.key)?;
                index.insert((LinkId::named(MAP, &link), lane), (side, section));
            }
        }
        let sections = run
            .lanes()
            .map(|lane| {
                let found = index.get(&(lane.link.id, lane.lane)).copied();
                found.ok_or("Unknown bridge lane")
            })
            .collect::<Result<_, _>>()?;
        let sides = std::array::from_fn(|i| {
            let mut rank = vec![0; nets[i].links.len()];
            for (n, &section) in nets[i].order.iter().enumerate() {
                rank[section] = n;
            }
            Side {
                rank,
                legs: vec![0; trips[i].len()],
                ..Side::default()
            }
        });
        Ok(Self {
            run,
            nets,
            trips,
            sections,
            slots: vec![(0, 0); trips[0].len() + trips[1].len()],
            sides,
            watched: [None; 2],
        })
    }

    /// Explain every movement of one slot in a direction.
    pub fn watch(&mut self, side: usize, slot: u32) {
        self.watched[side] = Some(slot);
        self.run.watch(workday::trip_key(side, slot));
    }

    /// Let the clock run to a second before which nobody departs.
    #[cfg(test)]
    pub fn skip(&mut self, second: u32) -> Result<(), String> {
        self.run.skip_to(second * 12)
    }

    /// Move for one second and record it by direction. Returns the time spent
    /// in the simulation.
    pub fn second(&mut self, out: &mut [Batch; 2], workers: usize) -> Result<u128, String> {
        for batch in out.iter_mut() {
            batch.bodies.clear();
            batch.changes.clear();
        }
        let mut elapsed = 0;
        for sub in 0..STEPS {
            let start = Instant::now();
            self.run.step(workers)?;
            elapsed += start.elapsed().as_nanos();
            // The first movement reports every trip the run cannot serve.
            if self.run.latest().step == 0
                && let Some(trip) = self
                    .run
                    .outcomes()
                    .find(|trip| matches!(trip.status, Status::Rejected(_)))
            {
                return Err(format!(
                    "Refused bridge trip {}: {:?}",
                    trip.id.key, trip.status
                ));
            }
            self.record(out, sub)?;
        }
        Ok(elapsed)
    }

    fn record(&mut self, out: &mut [Batch; 2], sub: usize) -> Result<(), String> {
        let Self {
            run,
            nets,
            trips,
            sections,
            slots,
            sides,
            watched,
        } = self;
        let movement = run.latest();
        for (number, key) in &movement.entries {
            let found = workday::slot_of(key).ok_or("Unknown bridge trip")?;
            *slots
                .get_mut(*number as usize)
                .ok_or("Too many bridge vehicles")? = found;
        }
        let mut stopped = [0; 2];
        let first = out.each_ref().map(|batch| batch.changes.len());
        for pose in &movement.vehicles {
            let (side, slot) = slots[pose.vehicle as usize];
            stopped[side] += usize::from(pose.speed == 0);
            out[side].bodies.push(Pose {
                vehicle: slot,
                lane: sections[pose.lane].1,
                ..*pose
            });
        }
        // The original records list an entry, then events by the section they
        // left, downstream first.
        let mut events = [Vec::new(), Vec::new()];
        for &event in &movement.events {
            let (Event::Admit(number) | Event::Exit(number) | Event::Transfer(number, _)) = event;
            let (side, slot) = slots[number as usize];
            let state = &mut sides[side];
            let path = &nets[side].paths[nets[side].route(slot)];
            let leg = &mut state.legs[slot as usize];
            let left = path[usize::from(*leg)];
            match event {
                Event::Admit(_) => {
                    state.admitted += 1;
                    out[side].changes.push(Event::Admit(slot));
                }
                Event::Transfer(_, lane) => {
                    *leg += 1;
                    let to = sections[lane].1;
                    events[side].push((state.rank[left], Event::Transfer(slot, to)));
                }
                Event::Exit(_) => {
                    state.arrived += 1;
                    events[side].push((state.rank[left], Event::Exit(slot)));
                }
            }
        }
        for (side, batch) in out.iter_mut().enumerate() {
            debug_assert!(batch.changes.len() <= first[side] + 1);
            events[side].sort_by_key(|(rank, _)| *rank);
            batch.changes.extend(events[side].iter().map(|e| e.1));
            batch.lateral[sub].clear();
            batch.passes[sub].clear();
            batch.decisions[sub] = None;
        }
        for change in &movement.lane_changes {
            let (side, slot) = slots[change.vehicle as usize];
            out[side].lateral[sub].push(LaneChange {
                vehicle: slot,
                from: sections[change.from].1,
                to: sections[change.to].1,
                start: change.start,
            });
        }
        for pass in &movement.passes {
            let (side, slot) = slots[pass.vehicle as usize];
            out[side].passes[sub].push(Pass {
                vehicle: slot,
                home: sections[pass.home].1,
                away: sections[pass.away].1,
                ..*pass
            });
        }
        for decision in &movement.decisions {
            let (side, slot) = slots[decision.vehicle as usize];
            let section = |(leg, lane, front, speed): (u16, usize, i32, i32)| {
                (leg, sections[lane].1, front, speed)
            };
            out[side].decisions[sub] = Some(Decision {
                vehicle: slot,
                before: decision.before.map(section),
                after: decision.after.map(section),
                limit: decision.limit.map(|limit| Limit {
                    leader: limit.leader.map(|n| slots[n as usize].1),
                    ..limit
                }),
                ..*decision
            });
        }
        for (side, batch) in out.iter_mut().enumerate() {
            let state = &mut sides[side];
            let trips = &trips[side];
            while trips
                .get(state.requested)
                .is_some_and(|r| r.second * 12 <= movement.step)
            {
                state.requested += 1;
            }
            // A watched trip stays visible while it waits to enter.
            if let Some(slot) = watched[side]
                && (slot as usize) < state.requested
                && batch.decisions[sub].is_none()
                && !run.has_entered(&workday::trip_key(side, slot))
            {
                batch.decisions[sub] = Some(waiting(slot));
            }
            let offmap = state.requested - state.admitted;
            batch.counts[sub] = Counts {
                requested: state.requested,
                active: state.admitted - state.arrived,
                offmap,
                waiting: offmap + stopped[side],
                arrived: state.arrived,
                unserved: 0,
            };
            batch.ends[sub] = (batch.bodies.len(), batch.changes.len());
        }
        Ok(())
    }
}

/// The watched driver has not entered the road yet.
pub(super) fn waiting(slot: u32) -> Decision {
    Decision {
        vehicle: slot,
        event: "wait",
        before: None,
        after: None,
        following: false,
        limit: None,
    }
}
