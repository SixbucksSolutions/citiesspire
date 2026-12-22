//! Vehicles moving over connected lanes, one movement at a time.
//!
//! Each lane owns a front-to-back queue. A front crossing into the next lane
//! changes queues once, retaining its exact overshoot. Lanes that lead into
//! the same lane take turns. The caller decides who enters, which route each
//! vehicle follows and who may pass. This module decides how they move.
use crate::motion::{CREEP, GAP, length, next_speed, safe_speed, stop_distance, top_speed};
use std::{collections::VecDeque, sync::Arc};

mod lanes;
mod meter;
mod passing;
#[cfg(test)]
mod tests;

pub use lanes::{LaneMap, LaneSpec};
pub use meter::Meter;
pub use passing::{LaneChange, Pass};

/// A vehicle ready to enter at the start of a route from
/// [`Traffic::add_route`]. Numbers are the
/// caller's own and must be unique among vehicles on the road. The lower
/// number wins an exact tie.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Vehicle {
    pub number: u32,
    pub truck: bool,
    pub route: usize,
    /// Whether this driver may overtake a slower truck.
    pub may_pass: bool,
}

/// Where a vehicle is after a movement. The front is measured from the start
/// of the lane.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pose {
    pub vehicle: u32,
    pub lane: usize,
    pub front: i32,
    pub speed: i32,
}

/// Each carries the vehicle's number. A transfer adds the lane it entered.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Event {
    Admit(u32),
    Transfer(u32, usize),
    Exit(u32),
}

/// Zero-based position along the route, lane, front and speed.
pub type Position = (u16, usize, i32, i32);

/// The nearest thing a driver must not pass, and what put it there.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Limit {
    pub front: i32,
    pub reason: &'static str,
    pub leader: Option<u32>,
}

/// Why the watched vehicle moved as it did.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Decision {
    pub vehicle: u32,
    pub event: &'static str,
    pub before: Option<Position>,
    pub after: Option<Position>,
    pub following: bool,
    pub limit: Option<Limit>,
}

/// Lanes from entry to exit, by route number.
type Routes = [Vec<usize>];

#[derive(Clone, Debug)]
struct Body {
    number: u32,
    front: i32,
    speed: i32,
    route: usize,
    leg: u16,
    truck: bool,
    may_pass: bool,
}

impl Body {
    fn position(&self, lane: usize) -> Position {
        (self.leg, lane, self.front, self.speed)
    }

    fn pose(&self, lane: usize) -> Pose {
        Pose {
            vehicle: self.number,
            lane,
            front: self.front,
            speed: self.speed,
        }
    }

    fn clearance(&self) -> i32 {
        self.front - length(self.truck) - GAP
    }

    fn next(&self, routes: &Routes) -> Option<usize> {
        routes[self.route].get(usize::from(self.leg) + 1).copied()
    }
}

/// The vehicles in one lane right now, front to back, and the claims on its
/// space. The road itself is a [`network::Lane`](crate::network::Lane), which
/// never changes.
#[derive(Clone, Debug, Default)]
struct LaneTraffic {
    bodies: VecDeque<Body>,
    // Incoming lane whose lead may cross. Never revoke a braking commitment.
    grant: Option<usize>,
    // Last front out of this lane. Its rear can still block a *different*
    // turn. A number check distinguishes it from later arrivals at a merge.
    crossing: Option<(usize, u32)>,
    reserved_exit: bool,
    // At most one pass reserves a given lane at a time.
    locked: bool,
    changing: Option<u32>,
    hold: Option<Limit>,
}

/// The last vehicle to cross out of a lane, while its rear or its gap still
/// occupies the end of it.
fn overhang(lanes: &[LaneTraffic], lane: usize) -> Option<&Body> {
    let (next, number) = lanes[lane].crossing?;
    let tail = lanes[next].bodies.back()?;
    (tail.number == number && tail.clearance() < 0).then_some(tail)
}

#[derive(Clone, Copy, Debug)]
struct Watch {
    number: u32,
    lane: Option<usize>,
    entered: bool,
}

/// Every vehicle on the road, and the commitments between them.
#[derive(Clone, Debug)]
pub struct Traffic {
    map: Arc<LaneMap>,
    // Added to lanes in poses, so callers can number several roads together.
    first_lane: usize,
    // Shared, because a copy of the road needs no copy of its routes.
    routes: Arc<Vec<Vec<usize>>>,
    lanes: Vec<LaneTraffic>,
    exits: Vec<Meter>,
    arrived: usize,
    watch: Option<Watch>,
    decision: Option<Decision>,
    /// Vehicles so far with permission to pass. Without any, nobody looks.
    passers: usize,
    /// The next movement, once there has been one.
    clock: Option<u64>,
    passes: Vec<Pass>,
    changes: Vec<LaneChange>,
}

impl Traffic {
    /// An empty road. `exit_rates` gives cars per hour for each exit gate the
    /// map names.
    pub fn new(map: Arc<LaneMap>, exit_rates: &[u64]) -> Result<Self, String> {
        if map.exits.len() != exit_rates.len() {
            return Err("Each exit gate needs a rate".into());
        }
        let exits = exit_rates.iter().map(|&rate| Meter::new(rate));
        Ok(Self {
            lanes: vec![LaneTraffic::default(); map.lanes.len()],
            map,
            first_lane: 0,
            routes: Arc::default(),
            exits: exits.collect::<Result<_, _>>()?,
            clock: None,
            arrived: 0,
            watch: None,
            decision: None,
            passers: 0,
            passes: Vec::new(),
            changes: Vec::new(),
        })
    }

    /// Report lanes in poses as if the first one had this number.
    pub(crate) fn number_from(&mut self, first_lane: usize) {
        self.first_lane = first_lane;
    }

    pub fn map(&self) -> &LaneMap {
        &self.map
    }

    /// Register a way through the lanes, from entry to exit, and return its
    /// number. The same lanes always give the same number.
    pub fn add_route(&mut self, lanes: &[usize]) -> Result<usize, String> {
        if let Some(known) = self.routes.iter().position(|r| r == lanes) {
            return Ok(known);
        }
        if lanes.is_empty() || lanes.len() > usize::from(u16::MAX) {
            return Err("A route needs 1 to 65,535 lanes".into());
        }
        if lanes[0] >= self.map.lanes.len() {
            return Err(format!("Unknown lane {}", lanes[0]));
        }
        if let Some(gap) = lanes.windows(2).find(|w| !self.map.leads_to(w[0], w[1])) {
            return Err(format!("Lane {} does not lead to lane {}", gap[0], gap[1]));
        }
        Arc::make_mut(&mut self.routes).push(lanes.to_vec());
        Ok(self.routes.len() - 1)
    }

    /// The lane where a route starts.
    pub fn start(&self, route: usize) -> Result<usize, String> {
        let lanes = self.routes.get(route);
        lanes
            .map(|r| r[0])
            .ok_or_else(|| format!("Unknown route {route}"))
    }

    /// Vehicles that have left the road so far.
    pub fn arrived(&self) -> usize {
        self.arrived
    }

    /// Clear length a new vehicle would have ahead of it, in mm. Negative
    /// means it cannot enter yet, because it does not fit, because the space
    /// is promised to a vehicle about to cross into the lane, or because it
    /// could stall at the boundary, too close to a driver waiting there.
    pub fn entry_room(&self, lane: usize, truck: bool) -> i32 {
        if self.lanes[lane].grant.is_some() {
            return -1;
        }
        let spec = &self.map.lanes[lane];
        // An empty lane with a free exit has nothing ahead to brake for,
        // unless a vehicle that crossed out of it still overhangs its end.
        let open = spec.exit_gate.map_or(i32::MAX, |_| spec.length_mm);
        let open = overhang(&self.lanes, lane)
            .map_or(open, |tail| open.min(spec.length_mm + tail.clearance()));
        let room = self.lanes[lane].bodies.back().map_or(open, Body::clearance) - length(truck);
        // Where other lanes lead here, a driver may be about to stop at the
        // boundary. Wait until the new vehicle can move a full gap past it.
        if !self.map.inlets[lane].is_empty() && room < GAP + CREEP {
            return -1;
        }
        room
    }

    /// Put a vehicle at the start of its route, already moving as fast as the
    /// space ahead allows.
    pub fn enter(&mut self, vehicle: Vehicle) -> Result<(), String> {
        let Vehicle {
            number,
            truck,
            route,
            may_pass,
        } = vehicle;
        let lane = self.start(route)?;
        let room = self.entry_room(lane, truck);
        if room < 0 {
            return Err(format!("No room for vehicle {number} on lane {lane}"));
        }
        self.lanes[lane].bodies.push_back(Body {
            number,
            front: length(truck),
            speed: top_speed(truck).min(safe_speed(room)),
            truck,
            route,
            leg: 0,
            may_pass,
        });
        self.passers += usize::from(may_pass);
        if let Some(watch) = self.watch.as_mut().filter(|w| w.number == number) {
            watch.lane = Some(lane);
            watch.entered = true;
        }
        Ok(())
    }

    /// Explain one vehicle's movements through [`Self::decision`], from now or
    /// from its entry until it leaves. Watching never changes how it moves.
    pub fn watch(&mut self, number: u32) {
        let here = |lane: &LaneTraffic| lane.bodies.iter().any(|b| b.number == number);
        self.watch = Some(Watch {
            number,
            lane: self.lanes.iter().position(here),
            entered: false,
        });
    }

    /// The watched vehicle's latest movement, if it is on the road or just left.
    pub fn decision(&self) -> Option<Decision> {
        self.decision
    }

    /// The watched vehicle, while it has yet to enter.
    pub fn awaited(&self) -> Option<u32> {
        self.watch.filter(|w| w.lane.is_none()).map(|w| w.number)
    }

    /// Resume an empty road at a later movement.
    pub fn skip_to(&mut self, step: u64) -> Result<(), String> {
        if self.lanes.iter().any(|lane| !lane.bodies.is_empty())
            || self.clock.is_some_and(|next| step < next)
        {
            return Err("Only an empty road can skip ahead".into());
        }
        self.clock = Some(step);
        Ok(())
    }

    /// Move everyone once. Appends where each vehicle ended up and what
    /// crossed a boundary, and returns how many stand still. Movements are
    /// consecutive, starting anywhere.
    pub fn step(
        &mut self,
        step: u64,
        poses: &mut Vec<Pose>,
        events: &mut Vec<Event>,
    ) -> Result<usize, String> {
        if self.clock.is_some_and(|next| next != step) {
            return Err(format!("Movement {step} is out of order"));
        }
        self.clock = Some(step + 1);
        self.decision = None;
        self.changes.clear();
        if self.passers > 0 {
            self.pass(step)?;
        }
        self.reserve(step);
        let map = Arc::clone(&self.map);
        let mut stopped = 0;
        for &lane in &map.order {
            stopped += self.move_lane(&map, lane, poses, events);
        }
        Ok(stopped)
    }

    fn reserve(&mut self, step: u64) {
        // Consider only leads that need a commitment before braking. Break
        // equal-distance ties by vehicle number, independent of lane order.
        let map = &self.map;
        for (target, inlets) in map.inlets.iter().enumerate() {
            if self.lanes[target].grant.is_some() {
                continue;
            }
            let choice = inlets
                .iter()
                .filter_map(|&source| {
                    let lead = self.lanes[source].bodies.front()?;
                    let room = map.lanes[source].length_mm - lead.front;
                    (room <= stop_distance(top_speed(lead.truck))
                        && lead.next(&self.routes) == Some(target))
                    .then_some((room, lead.number, source))
                })
                .min();
            self.lanes[target].grant = choice.map(|(_, _, source)| source);
        }

        // An unobstructed lead at cruise can book the exact step its rear
        // will clear the exit. Otherwise it waits at the last millimetre.
        for (meter, lanes) in self.exits.iter_mut().zip(&map.exits) {
            let candidate = lanes
                .iter()
                .filter(|&&lane| {
                    // A booked exit never brakes, so its way must be clear.
                    !self.lanes[lane].reserved_exit && overhang(&self.lanes, lane).is_none()
                })
                .filter_map(|&lane| {
                    let lead = self.lanes[lane].bodies.front()?;
                    let room = map.lanes[lane].length_mm + length(lead.truck) - lead.front;
                    lead.next(&self.routes)
                        .is_none()
                        .then_some((room, lead.number, lane, lead))
                })
                .min_by_key(|&(room, number, _, _)| (room, number));
            let Some((room, _, lane, lead)) = candidate else {
                continue;
            };
            let at = if room == 1 {
                step
            } else if lead.speed == top_speed(lead.truck) && room <= stop_distance(lead.speed) {
                step + u64::from(((room - 1) / lead.speed).cast_unsigned())
            } else {
                continue;
            };
            if meter.open(at) {
                meter.serve(at, lead.truck);
                self.lanes[lane].reserved_exit = true;
            }
        }
    }

    /// How far the lead of `source` may go when it turns into `target`.
    fn boundary_limit(&self, map: &LaneMap, source: usize, target: usize) -> Limit {
        let end = map.lanes[source].length_mm;
        let receiver = &self.lanes[target];
        // Other inlets have independent pavement up to the boundary. Until
        // the receiver opens, approach its boundary but do not enter it.
        let mut limit = if receiver.grant == Some(source) {
            let tail = receiver.bodies.back();
            Limit {
                front: end
                    + tail
                        .map_or(map.lanes[target].length_mm, Body::clearance)
                        .max(-1),
                reason: "receiver",
                leader: tail.map(|b| b.number),
            }
        } else {
            Limit {
                front: end - 1,
                reason: "seam",
                leader: None,
            }
        };
        if let Some(held) = self.crossing_limit(source, end)
            && held.front < limit.front
        {
            limit = held;
        }
        limit
    }

    /// Stay behind a vehicle that has yet to clear the end of this lane.
    fn crossing_limit(&self, lane: usize, end: i32) -> Option<Limit> {
        overhang(&self.lanes, lane).map(|tail| Limit {
            front: end + tail.clearance(),
            reason: "crossing",
            leader: Some(tail.number),
        })
    }

    fn move_lane(
        &mut self,
        map: &LaneMap,
        lane: usize,
        poses: &mut Vec<Pose>,
        events: &mut Vec<Event>,
    ) -> usize {
        // Keep observation and lateral holds out of the ordinary hot loop.
        let state = &self.lanes[lane];
        let watched = self.watch.is_some_and(|w| w.lane == Some(lane));
        if watched || state.hold.is_some() || state.changing.is_some() {
            self.advance_lane::<true>(map, lane, poses, events)
        } else {
            self.advance_lane::<false>(map, lane, poses, events)
        }
    }

    fn advance_lane<const CLOSELY: bool>(
        &mut self,
        map: &LaneMap,
        index: usize,
        poses: &mut Vec<Pose>,
        events: &mut Vec<Event>,
    ) -> usize {
        let end = map.lanes[index].length_mm;
        let watched = self.watch.filter(|_| CLOSELY);
        let is_watched = |body: &Body| watched.is_some_and(|w| w.number == body.number);
        if self.lanes[index].reserved_exit
            && let Some(lead) = self.lanes[index].bodies.front()
            && end + length(lead.truck) - lead.front <= lead.speed.max(1)
        {
            if is_watched(lead) {
                self.decision = Some(Decision {
                    vehicle: lead.number,
                    event: "exit",
                    before: Some(lead.position(index)),
                    after: None,
                    following: false,
                    limit: None,
                });
                self.watch = None;
            }
            events.push(Event::Exit(lead.number));
            self.lanes[index].bodies.pop_front();
            self.lanes[index].reserved_exit = false;
            self.arrived += 1;
        }
        let Some(lead) = self.lanes[index].bodies.front() else {
            return 0;
        };
        let target = lead.next(&self.routes);
        let free_exit = target.is_none() && map.lanes[index].exit_gate.is_none();
        // On a single-inlet continuation the same pavement and leader
        // carry across the boundary. At a merge the other approach owns
        // separate space up to the stop line. Only a granted inlet may
        // enter the next lane with the full bumper gap.
        let continuation = target.is_some_and(|to| {
            let next = &self.lanes[to];
            map.inlets[to].len() == 1 && !next.bodies.is_empty() && next.grant == Some(index)
        });
        let mut limit = match target {
            Some(to) => self.boundary_limit(map, index, to),
            // A free exit has no downstream obstacle. A short link must not
            // make its lead brake for a nonexistent terminal wall.
            None if free_exit => Limit {
                front: i32::MAX,
                reason: "free",
                leader: None,
            },
            None => Limit {
                front: end + length(lead.truck) - 1,
                reason: "terminal",
                leader: None,
            },
        };
        if target.is_none()
            && let Some(held) = self.crossing_limit(index, end)
            && held.front < limit.front
        {
            limit = held;
        }
        let mut stopped = 0;
        let first_lane = self.first_lane;
        let lane = &mut self.lanes[index];
        let lead_pose = poses.len();
        let mut following = continuation;
        for body in &mut lane.bodies {
            // The changing car has one pose. Its pre-movement rear is a
            // conservative moving limit for the other lane's first follower.
            if CLOSELY
                && let Some(held) = lane.hold
                && body.front <= held.front
                && held.front < limit.front
            {
                limit = held;
                following = true;
            }
            let reserved = !following && lane.reserved_exit;
            let before = body.position(index);
            if !reserved {
                body.speed =
                    next_speed(body.speed, body.truck, limit.front - body.front, following);
                if CLOSELY && lane.changing == Some(body.number) {
                    body.speed = body.speed.min(passing::longitudinal_cap());
                }
            }
            body.front += body.speed;
            if is_watched(body) {
                self.decision = Some(Decision {
                    vehicle: body.number,
                    event: if watched.is_some_and(|w| w.entered) {
                        "admit"
                    } else {
                        "move"
                    },
                    before: Some(before),
                    after: Some(body.position(index)),
                    following,
                    limit: (!reserved).then_some(limit),
                });
                if let Some(watch) = self.watch.as_mut() {
                    watch.entered = false;
                }
            }
            limit = Limit {
                front: body.clearance(),
                reason: "leader",
                leader: Some(body.number),
            };
            stopped += usize::from(body.speed == 0);
            poses.push(body.pose(first_lane + index));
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
            if is_watched(&body)
                && let Some(row) = self.decision.as_mut()
            {
                row.event = "transfer";
                row.after = Some(body.position(to));
                if let Some(watch) = self.watch.as_mut() {
                    watch.lane = Some(to);
                }
            }
            lane.crossing = Some((to, body.number));
            poses[lead_pose] = body.pose(first_lane + to);
            events.push(Event::Transfer(body.number, to));
            let receiver = &mut self.lanes[to];
            debug_assert_eq!(receiver.grant, Some(index));
            receiver.grant = None;
            receiver.bodies.push_back(body);
        } else if free_exit
            && lane
                .bodies
                .front()
                .is_some_and(|b| b.front - length(b.truck) >= end)
            && let Some(body) = lane.bodies.pop_front()
        {
            // The minimum gap is larger than one movement, so at most one
            // rear can clear here. It leaves at the end of this movement.
            if is_watched(&body) {
                if let Some(row) = self.decision.as_mut() {
                    row.event = "exit";
                    row.after = None;
                }
                self.watch = None;
            }
            poses.remove(lead_pose);
            events.push(Event::Exit(body.number));
            self.arrived += 1;
        }
        stopped
    }
}
