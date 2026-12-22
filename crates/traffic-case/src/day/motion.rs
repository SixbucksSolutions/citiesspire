//! One direction of the bridge, as a client of the traffic simulation. The
//! scenario supplies trips, slot routes, metering rates and who may pass.
//! The simulation moves the vehicles.
use super::{Counts, network::Network};
use crate::workday::DemandEvent;
pub(super) use citiesspire_traffic_sim::traffic::{Decision, Event, LaneChange, Pass, Pose};
use citiesspire_traffic_sim::traffic::{LaneMap, LaneSpec, Meter, Traffic, Vehicle};
use std::{
    collections::{BTreeSet, VecDeque},
    sync::Arc,
};

#[cfg(test)]
mod tests;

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

/// Every inventoried lane, with the deck lanes that lie side by side.
fn lane_map(net: &Network) -> Result<LaneMap, String> {
    let deck: Vec<_> = net
        .links
        .iter()
        .map(|link| {
            let (_, tail) = link.key.split_once(".deck.D")?;
            let (lane, section) = tail.split_once(".part.")?;
            Some((lane.parse::<u8>().ok()?, section))
        })
        .collect();
    let mut lanes: Vec<_> = net
        .links
        .iter()
        .enumerate()
        .map(|(i, link)| LaneSpec {
            length_mm: link.length,
            beside: deck[i].map_or_else(Vec::new, |(lane, section)| {
                (0..deck.len())
                    .filter(|&j| {
                        deck[j].is_some_and(|(other, part)| {
                            section == part && lane.abs_diff(other) == 1
                        })
                    })
                    .collect()
            }),
            exit_gate: None,
        })
        .collect();
    for path in &net.paths {
        // All exits on one side share a single metered rate.
        let &last = path.last().ok_or("Empty workday path")?;
        lanes[last].exit_gate = Some(0);
    }
    let connections: BTreeSet<_> = net
        .paths
        .iter()
        .flat_map(|path| path.windows(2).map(|edge| (edge[0], edge[1])))
        .collect();
    let connections: Vec<_> = connections.into_iter().collect();
    LaneMap::new(lanes, &connections, net.order.clone())
}

pub(super) struct Road<'a> {
    net: &'a Network,
    demand: &'a [DemandEvent],
    traffic: Traffic,
    // Trips waiting for each lane, as indices into the demand.
    pending: Vec<VecDeque<usize>>,
    requested: usize,
    offmap: usize,
    entrance: Meter,
    policy: Policy,
    west: bool,
}

impl<'a> Road<'a> {
    pub(super) fn new(
        net: &'a Network,
        demand: &'a [DemandEvent],
        west: bool,
    ) -> Result<Self, String> {
        let direction = if west { "west" } else { "east" };
        if demand.iter().enumerate().any(|(i, r)| {
            r.direction != direction
                || usize::try_from(r.slot) != Ok(i)
                || (i > 0 && demand[i - 1].second > r.second)
        }) {
            return Err(format!(
                "Invalid {direction} workday trip order or direction"
            ));
        }
        let exit_rate = if west { 6_500 } else { 7_500 };
        let mut traffic = Traffic::new(Arc::new(lane_map(net)?), &[exit_rate])?;
        for (route, path) in net.paths.iter().enumerate() {
            if traffic.add_route(path)? != route {
                return Err("Two workday routes use the same lanes".into());
            }
        }
        Ok(Self {
            net,
            demand,
            traffic,
            pending: vec![VecDeque::new(); net.links.len()],
            requested: 0,
            offmap: 0,
            entrance: Meter::new(if west { 10_800 } else { 12_000 }),
            policy: Policy::Mandatory,
            west,
        })
    }

    pub(super) fn set_policy(&mut self, policy: Policy) {
        self.policy = policy;
    }

    /// Explain every movement of one slot.
    pub(super) fn watch(&mut self, slot: u32) {
        self.traffic.watch(slot);
    }

    pub(super) fn decision(&self) -> Option<Decision> {
        // An off-map trip stays visible even when it has no pose.
        self.traffic.decision().or_else(|| {
            self.traffic
                .awaited()
                .filter(|&slot| (slot as usize) < self.requested)
                .map(waiting)
        })
    }

    pub(super) fn lane_changes(&self) -> &[LaneChange] {
        self.traffic.lane_changes()
    }

    pub(super) fn active_passes(&self) -> &[Pass] {
        self.traffic.passes()
    }

    fn admit(&mut self, step: u64, events: &mut Vec<Event>) -> Result<(), String> {
        if !self.entrance.open(step) {
            return Ok(());
        }
        // The earliest trip with physical space wins. A blocked lane does
        // not stop the others from using theirs.
        let entry = self
            .pending
            .iter()
            .enumerate()
            .filter_map(|(link, queue)| {
                let &index = queue.front()?;
                let room = self.traffic.entry_room(link, self.demand[index].truck);
                (room >= 0).then_some((index, link))
            })
            .min();
        if let Some((index, link)) = entry {
            let r = &self.demand[index];
            self.entrance.serve(step, r.truck);
            self.pending[link].pop_front();
            self.offmap -= 1;
            self.traffic.enter(Vehicle {
                number: r.slot,
                truck: r.truck,
                route: self.net.route(r.slot),
            })?;
            events.push(Event::Admit(r.slot));
        }
        Ok(())
    }

    pub(super) fn step(
        &mut self,
        second: u32,
        substep: u8,
        poses: &mut Vec<Pose>,
        events: &mut Vec<Event>,
    ) -> Result<Counts, String> {
        let step = u64::from(second) * 12 + u64::from(substep);
        if substep == 0 {
            while let Some(r) = self.demand.get(self.requested) {
                if r.second > second {
                    break;
                }
                if r.second < second {
                    return Err(format!("Missed workday departure at slot {}", r.slot));
                }
                let source = self.net.paths[self.net.route(r.slot)][0];
                self.pending[source].push_back(self.requested);
                self.requested += 1;
                self.offmap += 1;
            }
        }
        self.admit(step, events)?;
        let before = poses.len();
        let (policy, west) = (self.policy, self.west);
        let allows = move |slot| policy.allows(west, slot);
        let may_pass: Option<&dyn Fn(u32) -> bool> =
            (policy != Policy::Mandatory).then_some(&allows);
        let stopped = self.traffic.step(step, may_pass, poses, events)?;
        Ok(Counts {
            requested: self.requested,
            arrived: self.traffic.arrived(),
            active: poses.len() - before,
            offmap: self.offmap,
            waiting: self.offmap + stopped,
            unserved: 0,
        })
    }
}
