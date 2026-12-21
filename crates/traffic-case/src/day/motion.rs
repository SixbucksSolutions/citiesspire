//! One acyclic direction. Each link owns a front-to-back queue. A front
//! crossing a seam changes queues once, retaining its exact overshoot.
use super::{
    Counts,
    follow::{Decision, Limit, Position},
    network::Network,
};
pub(super) use crate::peak::motion::length;
use crate::{
    peak::motion::{GAP, Meter, next_speed, safe_speed, stop_distance, top_speed},
    workday::Request,
};
use std::collections::VecDeque;

mod passing;
pub(super) use passing::{LaneEvent, Pass, Policy};

#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Pose {
    pub slot: u32,
    pub link: usize,
    pub front: i32,
    pub speed: i32,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Event {
    Admit(u32),
    Transfer(u32, usize),
    Exit(u32),
}

struct Body {
    slot: u32,
    front: i32,
    speed: i32,
    leg: u8,
    truck: bool,
}

impl Body {
    fn position(&self, link: usize) -> Position {
        (self.leg, link, self.front, self.speed)
    }

    fn pose(&self, link: usize) -> Pose {
        Pose {
            slot: self.slot,
            link,
            front: self.front,
            speed: self.speed,
        }
    }

    fn clearance(&self) -> i32 {
        self.front - length(self.truck) - GAP
    }

    fn next(&self, net: &Network) -> Option<usize> {
        net.paths[net.route(self.slot)]
            .get(usize::from(self.leg) + 1)
            .copied()
    }
}

#[derive(Default)]
struct Lane {
    pending: VecDeque<usize>,
    bodies: VecDeque<Body>,
    inlets: Vec<usize>,
    // Incoming lane whose lead may cross. Never revoke a braking commitment.
    grant: Option<usize>,
    // Last front out of this lane. Its rear can still block a *different*
    // turn. A slot check distinguishes it from later arrivals at a merge.
    crossing: Option<(usize, u32)>,
    reserved_exit: bool,
    // At most one pass reserves a given deck section at a time.
    locked: bool,
    changing: Option<u32>,
    hold: Option<Limit>,
}

pub(super) struct Road<'a> {
    net: &'a Network,
    requests: &'a [Request],
    lanes: Vec<Lane>,
    requested: usize,
    arrived: usize,
    entrance: Meter,
    exit: Meter,
    pub(super) selected: Option<u32>,
    pub(super) decision: Option<Decision>,
    selected_link: Option<usize>,
    passing: passing::Passing,
    pub(super) lane_events: Vec<LaneEvent>,
}

impl<'a> Road<'a> {
    pub(super) fn new(
        net: &'a Network,
        requests: &'a [Request],
        west: bool,
    ) -> Result<Self, String> {
        let direction = if west { "west" } else { "east" };
        if requests.iter().enumerate().any(|(i, r)| {
            r.direction != direction
                || usize::try_from(r.slot) != Ok(i)
                || (i > 0 && requests[i - 1].second > r.second)
        }) {
            return Err(format!(
                "Invalid {direction} workday request order or direction"
            ));
        }
        // One seam must suffice to hold both the longest tail and all
        // stopping room. This also rules out a second transfer in one step.
        let minimum = length(true) + GAP + stop_distance(top_speed(false));
        if net.links.iter().any(|link| link.length <= minimum) {
            return Err("Workday section too short for one-seam braking".into());
        }
        let mut lanes: Vec<_> = net.links.iter().map(|_| Lane::default()).collect();
        for path in &net.paths {
            if path.is_empty() || path.len() > usize::from(u8::MAX) {
                return Err("Invalid workday path size".into());
            }
            for edge in path.windows(2) {
                let inlets = &mut lanes[edge[1]].inlets;
                if !inlets.contains(&edge[0]) {
                    inlets.push(edge[0]);
                }
            }
        }
        Ok(Self {
            net,
            requests,
            lanes,
            requested: 0,
            arrived: 0,
            entrance: Meter::new(if west { 10_800 } else { 12_000 }),
            exit: Meter::new(if west { 6_500 } else { 7_500 }),
            selected: None,
            decision: None,
            selected_link: None,
            passing: passing::Passing::new(net, west),
            lane_events: Vec::new(),
        })
    }

    fn admit(&mut self, step: u64, events: &mut Vec<Event>) {
        if !self.entrance.open(step) {
            return;
        }
        let entry = self
            .lanes
            .iter()
            .enumerate()
            .filter_map(|(link, lane)| {
                let &index = lane.pending.front()?;
                let r = &self.requests[index];
                let room = lane
                    .bodies
                    .back()
                    .map_or(self.net.links[link].length, Body::clearance)
                    - length(r.truck);
                (room >= 0).then_some((index, link, room))
            })
            .min();
        if let Some((index, link, room)) = entry {
            let r = &self.requests[index];
            self.entrance.serve(step, r.truck);
            let lane = &mut self.lanes[link];
            lane.pending.pop_front();
            lane.bodies.push_back(Body {
                slot: r.slot,
                front: length(r.truck),
                speed: top_speed(r.truck).min(safe_speed(room)),
                truck: r.truck,
                leg: 0,
            });
            events.push(Event::Admit(r.slot));
            if self.selected == Some(r.slot) {
                self.selected_link = Some(link);
            }
        }
    }

    fn reserve(&mut self, step: u64) {
        // Consider only leads that need a commitment before braking. Break
        // equal-distance ties by original slot, independent of lane order.
        for &target in &self.net.order {
            if self.lanes[target].grant.is_some() {
                continue;
            }
            let choice = self.lanes[target]
                .inlets
                .iter()
                .filter_map(|&source| {
                    let lead = self.lanes[source].bodies.front()?;
                    let room = self.net.links[source].length - lead.front;
                    (room <= stop_distance(top_speed(lead.truck))
                        && lead.next(self.net) == Some(target))
                    .then_some((room, lead.slot, source))
                })
                .min();
            self.lanes[target].grant = choice.map(|(_, _, source)| source);
        }

        // As in #0079, an unobstructed terminal lead at cruise can book
        // the exact step its rear will clear. Otherwise wait at the last mm.
        let candidate = self
            .lanes
            .iter()
            .enumerate()
            .filter(|(_, lane)| !lane.reserved_exit)
            .filter_map(|(link, lane)| {
                let lead = lane.bodies.front()?;
                let room = self.net.links[link].length + length(lead.truck) - lead.front;
                lead.next(self.net)
                    .is_none()
                    .then_some((room, lead.slot, link, lead))
            })
            .min_by_key(|&(room, slot, _, _)| (room, slot));
        let Some((room, _, link, lead)) = candidate else {
            return;
        };
        let at = if room == 1 {
            step
        } else if lead.speed == top_speed(lead.truck) && room <= stop_distance(lead.speed) {
            step + u64::from(((room - 1) / lead.speed).cast_unsigned())
        } else {
            return;
        };
        if self.exit.open(at) {
            self.exit.serve(at, lead.truck);
            self.lanes[link].reserved_exit = true;
        }
    }

    fn seam_limit(&self, source: usize, target: usize) -> Limit {
        let end = self.net.links[source].length;
        let receiver = &self.lanes[target];
        // Other inlets have independent pavement up to the seam. Until
        // the receiver opens, approach its boundary but do not enter it.
        let mut limit = if receiver.grant == Some(source) {
            let tail = receiver.bodies.back();
            Limit {
                front: end
                    + tail
                        .map_or(self.net.links[target].length, Body::clearance)
                        .max(-1),
                reason: "receiver",
                leader: tail.map(|b| b.slot),
            }
        } else {
            Limit {
                front: end - 1,
                reason: "seam",
                leader: None,
            }
        };
        if let Some((previous, slot)) = self.lanes[source].crossing
            && let Some(tail) = self.lanes[previous].bodies.back()
            && tail.slot == slot
            && tail.clearance() < 0
            && end + tail.clearance() < limit.front
        {
            limit = Limit {
                front: end + tail.clearance(),
                reason: "crossing",
                leader: Some(slot),
            };
        }
        limit
    }

    fn move_lane(&mut self, link: usize, poses: &mut Vec<Pose>, events: &mut Vec<Event>) -> usize {
        // Keep observation and lateral holds out of the ordinary hot loop.
        let lane = &self.lanes[link];
        if self.selected_link == Some(link) || lane.hold.is_some() || lane.changing.is_some() {
            self.advance_lane::<true>(link, poses, events)
        } else {
            self.advance_lane::<false>(link, poses, events)
        }
    }

    fn advance_lane<const FOLLOW: bool>(
        &mut self,
        link: usize,
        poses: &mut Vec<Pose>,
        events: &mut Vec<Event>,
    ) -> usize {
        let end = self.net.links[link].length;
        if self.lanes[link].reserved_exit
            && let Some(lead) = self.lanes[link].bodies.front()
            && end + length(lead.truck) - lead.front <= lead.speed.max(1)
        {
            if FOLLOW && self.selected == Some(lead.slot) {
                self.decision = Some(Decision {
                    event: "exit",
                    before: Some(lead.position(link)),
                    ..Decision::wait(lead.slot)
                });
                self.selected = None;
                self.selected_link = None;
            }
            events.push(Event::Exit(lead.slot));
            self.lanes[link].bodies.pop_front();
            self.lanes[link].reserved_exit = false;
            self.arrived += 1;
        }
        let Some(lead) = self.lanes[link].bodies.front() else {
            return 0;
        };
        let target = lead.next(self.net);
        // On a single-inlet continuation the same pavement and leader
        // carry across the boundary. At a merge the other approach owns
        // separate space up to the stop line. Only a granted inlet may
        // enter the next link with the full bumper gap.
        let continuation = target.is_some_and(|to| {
            let next = &self.lanes[to];
            next.inlets.len() == 1 && !next.bodies.is_empty() && next.grant == Some(link)
        });
        let mut limit = target.map_or_else(
            || Limit {
                front: end + length(lead.truck) - 1,
                reason: "terminal",
                leader: None,
            },
            |to| self.seam_limit(link, to),
        );
        let mut waiting = 0;
        let lane = &mut self.lanes[link];
        let lead_pose = poses.len();
        let mut following = continuation;
        for body in &mut lane.bodies {
            // The changing car has one pose. Its pre-movement rear is a
            // conservative moving limit for the other lane's first follower.
            if FOLLOW
                && let Some(held) = lane.hold
                && body.front <= held.front
                && held.front < limit.front
            {
                limit = held;
                following = true;
            }
            let reserved = !following && lane.reserved_exit;
            let before = body.position(link);
            if !reserved {
                body.speed =
                    next_speed(body.speed, body.truck, limit.front - body.front, following);
                if FOLLOW && lane.changing == Some(body.slot) {
                    body.speed = body.speed.min(passing::longitudinal_cap());
                }
            }
            body.front += body.speed;
            if FOLLOW && self.selected == Some(body.slot) {
                self.decision = Some(Decision {
                    slot: body.slot,
                    event: if self.decision.is_some() {
                        "admit"
                    } else {
                        "move"
                    },
                    before: Some(before),
                    after: Some(body.position(link)),
                    following,
                    limit: (!reserved).then_some(limit),
                });
            }
            limit = Limit {
                front: body.clearance(),
                reason: "leader",
                leader: Some(body.slot),
            };
            waiting += usize::from(body.speed == 0);
            poses.push(body.pose(link));
            following = true;
        }
        if let Some(to) = target
            && lane.bodies.front().is_some_and(|b| b.front >= end)
            && let Some(mut body) = lane.bodies.pop_front()
        {
            // The receiver has already moved. Keep this body's old local
            // clearance for its followers above, then change coordinates.
            body.front -= end;
            body.leg += 1;
            if FOLLOW
                && self.selected == Some(body.slot)
                && let Some(row) = self.decision.as_mut()
            {
                self.selected_link = Some(to);
                row.event = "transfer";
                row.after = Some(body.position(to));
            }
            lane.crossing = Some((to, body.slot));
            poses[lead_pose] = body.pose(to);
            events.push(Event::Transfer(body.slot, to));
            let receiver = &mut self.lanes[to];
            debug_assert_eq!(receiver.grant, Some(link));
            receiver.grant = None;
            receiver.bodies.push_back(body);
        }
        waiting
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
            while let Some(r) = self.requests.get(self.requested) {
                if r.second > second {
                    break;
                }
                if r.second < second {
                    return Err(format!("Missed workday departure at slot {}", r.slot));
                }
                let source = self.net.paths[self.net.route(r.slot)][0];
                self.lanes[source].pending.push_back(self.requested);
                self.requested += 1;
            }
        }
        // An off-map request stays visible even when it has no pose. On
        // admission its first on-road decision replaces the wait row.
        self.decision = self
            .selected
            .filter(|&slot| self.selected_link.is_none() && (slot as usize) < self.requested)
            .map(Decision::wait);
        self.admit(step, events);
        if self.passing.policy != Policy::Mandatory || !self.active_passes().is_empty() {
            self.pass(step)?;
        } else {
            self.lane_events.clear();
        }
        self.reserve(step);
        let before = poses.len();
        let mut stopped = 0;
        let mut offmap = 0;
        for &link in &self.net.order {
            offmap += self.lanes[link].pending.len();
            stopped += self.move_lane(link, poses, events);
        }
        Ok(Counts {
            requested: self.requested,
            arrived: self.arrived,
            active: poses.len() - before,
            offmap,
            waiting: offmap + stopped,
            unserved: 0,
        })
    }
}
