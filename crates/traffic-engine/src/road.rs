//! Closed batches on independent one-way links, with one entry per link.
//! Uses the same longitudinal motion as the bridge, with free downstream exits.
//! This profile has no turns, merges, rerouting, signals or lane changes.
use crate::{
    TripProposal,
    admission::{AdmissionBatch, Outcome, Scenario},
    motion::{CAR_SPEED, GAP, length, next_speed, safe_speed, top_speed},
};
use serde_json::{Value, json};
use std::collections::{BTreeMap, VecDeque};

#[derive(Debug, Clone)]
pub struct Link {
    pub origin: String,
    pub destination: String,
    pub length_mm: i32,
}

#[derive(Clone)]
struct Body {
    id: String,
    truck: bool,
    front: i32,
    speed: i32,
}

impl Body {
    fn clearance(&self) -> i32 {
        self.front - length(self.truck) - GAP
    }
}

#[derive(Clone)]
struct Lane {
    link: Link,
    bodies: VecDeque<Body>,
}

impl Lane {
    fn entry_room(&self, truck: bool) -> i32 {
        self.bodies.back().map_or(i32::MAX, Body::clearance) - length(truck)
    }

    fn enter(&mut self, truck: bool, id: &str) {
        let room = self.entry_room(truck);
        self.bodies.push_back(Body {
            id: id.to_owned(),
            truck,
            front: length(truck),
            speed: top_speed(truck).min(safe_speed(room)),
        });
    }

    fn advance(&mut self) -> Option<String> {
        let mut limit = None;
        for body in &mut self.bodies {
            // A free exit has no downstream obstacle. A short link must
            // not make the leader brake for a nonexistent terminal wall.
            let room = limit.map_or(i32::MAX, |front| front - body.front);
            body.speed = next_speed(body.speed, body.truck, room, limit.is_some());
            body.front += body.speed;
            limit = Some(body.clearance());
        }
        // With the minimum gap larger than one movement, at most one rear
        // can cross on each link. Commit the exit at the end of the movement.
        if self
            .bodies
            .front()
            .is_some_and(|body| body.front - length(body.truck) >= self.link.length_mm)
        {
            return self.bodies.pop_front().map(|body| body.id);
        }
        None
    }
}

/// An immutable in-process snapshot. Includes pending requests, reservations,
/// positions, identities, time and the scenario. No worker layout is captured.
#[derive(Clone)]
pub struct Checkpoint {
    admissions: AdmissionBatch,
    lanes: Vec<Lane>,
    by_origin: BTreeMap<String, usize>,
}

/// An independently driven run. Callers choose when to step and observe.
pub struct RoadRun {
    state: Checkpoint,
}

impl RoadRun {
    /// Validate the closed scenario before accepting any proposed journey.
    /// The profile expresses speed in mm per 1/12 second.
    pub fn new(
        scenario: Scenario,
        mut links: Vec<Link>,
        proposals: Vec<TripProposal>,
    ) -> Result<Self, String> {
        if scenario.steps_per_second != 12
            || scenario
                .vehicle_types
                .iter()
                .any(|v| !matches!(v.as_str(), "car" | "truck"))
        {
            return Err("Road profile requires 12 movements per second and car/truck types".into());
        }
        links.sort_by(|a, b| a.origin.cmp(&b.origin));
        let mut by_origin = BTreeMap::new();
        for (i, link) in links.iter().enumerate() {
            if !scenario.origins.contains(&link.origin)
                || !scenario.destinations.contains(&link.destination)
                || !(length(true)..=i32::MAX - length(true) - CAR_SPEED).contains(&link.length_mm)
                || by_origin.insert(link.origin.clone(), i).is_some()
            {
                return Err("Invalid or duplicate direct link".into());
            }
        }
        if by_origin.len() != scenario.origins.len() || links.is_empty() {
            return Err("Each origin must have one direct link".into());
        }
        let admissions = AdmissionBatch::with_routes(scenario, proposals, |trip| {
            links[by_origin[&trip.origin]].destination == trip.destination
        })?;
        Ok(Self {
            state: Checkpoint {
                admissions,
                by_origin,
                lanes: links
                    .into_iter()
                    .map(|link| Lane {
                        link,
                        bodies: VecDeque::new(),
                    })
                    .collect(),
            },
        })
    }

    pub fn checkpoint(&self) -> Checkpoint {
        self.state.clone()
    }
    pub fn restore(state: Checkpoint) -> Self {
        Self { state }
    }

    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        self.state.admissions.outcomes()
    }

    pub fn trip(&self, id: &crate::TripKey) -> Option<&crate::VehicleTrip> {
        self.state.admissions.trip(id)
    }

    /// The initial step also reports invalid submissions, even if none can move.
    pub fn finished(&self) -> bool {
        self.state.admissions.next_step() != Some(0)
            && self.state.admissions.exhausted()
            && self.state.lanes.iter().all(|lane| lane.bodies.is_empty())
    }

    /// Advance a movement with one or two workers. Both schedules consume
    /// the same admitted vehicles and collect observations in origin order.
    pub fn advance(&mut self, workers: usize) -> Result<Value, String> {
        if !matches!(workers, 1 | 2) || self.finished() {
            return Err("Expected an unfinished run and one or two workers".into());
        }
        // This small reference run stages a whole movement. A failed worker
        // cannot leave admissions or one lane committed ahead of the other.
        let mut candidate = self.checkpoint();
        let Checkpoint {
            admissions,
            lanes,
            by_origin,
        } = &mut candidate;
        let step = admissions.next_step().ok_or("Trip clock exhausted")?;
        let grants = admissions.advance_when(|trip| {
            lanes[by_origin[&trip.origin]].entry_room(trip.vehicle_type == "truck") >= 0
        })?;
        for id in grants {
            let (trip, vehicle) = admissions.entry(&id).ok_or("Missing granted identity")?;
            lanes[by_origin[&trip.origin]].enter(trip.vehicle_type == "truck", vehicle);
        }
        let advance = |part: &mut [Lane]| {
            part.iter_mut()
                .filter_map(Lane::advance)
                .collect::<Vec<_>>()
        };
        let arrivals = if workers == 2 && lanes.len() > 1 {
            let middle = lanes.len() / 2;
            let (left, right) = lanes.split_at_mut(middle);
            std::thread::scope(|scope| {
                let secondary = std::thread::Builder::new()
                    .spawn_scoped(scope, || advance(right))
                    .map_err(|e| e.to_string())?;
                let mut first = advance(left);
                first.extend(secondary.join().map_err(|_| "Road worker failed")?);
                Ok::<_, String>(first)
            })?
        } else {
            advance(lanes)
        };
        let vehicles: Vec<_> = lanes
            .iter()
            .flat_map(|lane| {
                lane.bodies.iter().map(|b| {
                    json!({"vehicle_id":b.id,"origin":lane.link.origin,"front_mm":b.front,
                   "speed_mm_per_step":b.speed})
                })
            })
            .collect();
        let outcomes: Vec<_> = admissions.outcomes().map(|o| o.to_value()).collect();
        let turn = json!({
            "schema":"citiesspire.road-step.v1", "step":step, "seed":admissions.seed(),
            "creations":admissions.creations(step), "outcomes":outcomes,
            "vehicles":vehicles, "arrivals":arrivals
        });
        self.state = candidate;
        Ok(turn)
    }
}
