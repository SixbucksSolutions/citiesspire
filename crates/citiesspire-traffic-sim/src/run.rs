//! One execution of traffic on a road network, from its first movement on.
//!
//! This version moves each trip along one single-lane link, with one link
//! starting at each node and free downstream exits. A two-way street works as
//! two links. It has no turns, merges, rerouting, signals or lane changes. It
//! uses the same longitudinal motion as the bridge.
use crate::{
    TripKey, TripProposal, VehicleTrip,
    admission::{AdmissionBatch, Outcome, Scenario},
    motion::{CAR_SPEED, GAP, length, next_speed, safe_speed, top_speed},
    network::{Link, RoadNetwork},
};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use uuid::Uuid;

/// Movements per simulated second. Speeds are in mm per movement.
const STEPS_PER_SECOND: u32 = 12;

/// What a run accepts, apart from the roads and the seed. Trips cannot
/// register a new source, vehicle type, vehicle or traveler.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RunRules {
    /// Names the simulated world. New vehicle IDs derive from it, the seed
    /// and the trip's key.
    pub world: String,
    pub sources: BTreeSet<String>,
    /// Any of `car` and `truck`.
    pub vehicle_types: BTreeSet<String>,
    /// Existing vehicles and their types.
    pub vehicles: BTreeMap<String, String>,
    pub travelers: BTreeSet<String>,
}

#[derive(Clone, Debug)]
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

/// The vehicles on one link, front to back.
#[derive(Clone, Debug, Default)]
struct Traffic {
    bodies: VecDeque<Body>,
}

impl Traffic {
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

    fn advance(&mut self, length_mm: i32) -> Option<String> {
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
            .is_some_and(|body| body.front - length(body.truck) >= length_mm)
        {
            return self.bodies.pop_front().map(|body| body.id);
        }
        None
    }
}

/// Trips that took effect at one movement, as recorded by a run.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Submission {
    /// The movement they were submitted before.
    pub at: u32,
    /// In order of delivery, which has no effect on the turns.
    pub trips: Vec<TripProposal>,
}

/// Everything a movement can change. `traffic` is parallel to the run's links.
#[derive(Clone, Debug)]
struct State {
    admissions: AdmissionBatch,
    traffic: Vec<Traffic>,
}

/// An immutable in-process snapshot. Includes pending requests, reservations,
/// positions, identities, time, the seed, the rules and the record of
/// submissions. It names the network it needs, and captures neither the
/// worker layout nor the run's ID.
#[derive(Clone, Debug)]
pub struct Checkpoint {
    network: String,
    state: State,
    submissions: Vec<Submission>,
}

/// One execution on a [`RoadNetwork`], with exactly one seed. The run holds
/// the clock, the trips and every vehicle. It only reads the network, so
/// several runs can share the same roads. Callers choose when to step and
/// observe.
#[derive(Debug)]
pub struct SimulationRun<'net> {
    id: String,
    network: &'net RoadNetwork,
    /// The network's links in order of the node they start from.
    links: Vec<&'net Link>,
    by_origin: BTreeMap<&'net str, usize>,
    state: State,
    /// Kept out of `state`, which every movement copies.
    submissions: Vec<Submission>,
}

impl<'net> SimulationRun<'net> {
    /// Start a run with no trips yet. Fails if this version cannot move
    /// traffic on the network.
    pub fn new(network: &'net RoadNetwork, rules: RunRules, seed: i64) -> Result<Self, String> {
        if rules
            .vehicle_types
            .iter()
            .any(|v| !matches!(v.as_str(), "car" | "truck"))
        {
            return Err("Vehicle types must be car or truck".into());
        }
        let (links, by_origin) = supported(network)?;
        let admissions = AdmissionBatch::open(Scenario {
            world: rules.world,
            seed,
            steps_per_second: STEPS_PER_SECOND,
            sources: rules.sources,
            origins: links.iter().map(|link| link.from.clone()).collect(),
            destinations: links.iter().map(|link| link.to.clone()).collect(),
            vehicle_types: rules.vehicle_types,
            vehicles: rules.vehicles,
            travelers: rules.travelers,
        })?;
        let traffic = vec![Traffic::default(); links.len()];
        Ok(Self {
            id: new_id(),
            network,
            links,
            by_origin,
            state: State {
                admissions,
                traffic,
            },
            submissions: Vec::new(),
        })
    }

    /// `run_` and a UUIDv7, unique to this run. It identifies the run and
    /// nothing in the simulation is derived from it. Committed turns and
    /// checkpoints leave it out, so equal runs stay byte for byte equal.
    pub fn id(&self) -> &str {
        &self.id
    }

    pub fn seed(&self) -> i64 {
        self.state.admissions.seed()
    }

    pub fn network(&self) -> &'net RoadNetwork {
        self.network
    }

    /// Hand the run trips at any time between movements, all at once or in
    /// parts. They take effect at the next movement. Between two movements,
    /// neither the parts nor their order affects the turns. The record in
    /// [`Self::submissions`] does keep the order of delivery.
    ///
    /// Submitting an identical trip again changes nothing, even after it has
    /// departed. An error also changes nothing. It reports a malformed trip, a
    /// new trip that asks to depart before [`Self::next_step`], or a changed
    /// version of a trip submitted before an earlier movement. A trip the run
    /// cannot serve is not an error: read its rejection in [`Self::outcomes`].
    pub fn submit(&mut self, trips: impl IntoIterator<Item = TripProposal>) -> Result<(), String> {
        let (links, by_origin) = (&self.links, &self.by_origin);
        let next = self.next_step();
        let changed = self.state.admissions.submit(trips, |trip| {
            by_origin
                .get(trip.origin.as_str())
                .is_some_and(|&i| links[i].to == trip.destination)
        })?;
        if let Some(at) = next
            && !changed.is_empty()
        {
            match self.submissions.last_mut() {
                Some(last) if last.at == at => last.trips.extend(changed),
                _ => self.submissions.push(Submission { at, trips: changed }),
            }
        }
        Ok(())
    }

    /// Every submitted trip that changed this run, grouped by movement in
    /// ascending order. Submit each group before the same movement of a fresh
    /// run on the same network, rules and seed, and its turns are identical.
    ///
    /// Includes rejected trips and the versions that made a key conflict.
    /// Retries that changed nothing are left out. A restored run keeps the
    /// record from the start of the original.
    ///
    /// Trips within a group are in the order they were delivered, so two runs
    /// with identical turns can hold different records. Compare the turns they
    /// replay, never the records themselves.
    pub fn submissions(&self) -> &[Submission] {
        &self.submissions
    }

    /// The movement the next [`Self::advance`] performs, and the earliest
    /// departure a new trip can ask for. None when the clock is exhausted.
    pub fn next_step(&self) -> Option<u32> {
        self.state.admissions.next_step()
    }

    pub fn checkpoint(&self) -> Checkpoint {
        Checkpoint {
            network: self.network.id().to_owned(),
            state: self.state.clone(),
            submissions: self.submissions.clone(),
        }
    }

    /// Continue from a checkpoint as a new run, with its own ID, on the same
    /// network.
    pub fn restore(network: &'net RoadNetwork, checkpoint: Checkpoint) -> Result<Self, String> {
        if checkpoint.network != network.id() {
            return Err(format!(
                "Checkpoint needs {}, not {}",
                checkpoint.network,
                network.id()
            ));
        }
        let (links, by_origin) = supported(network)?;
        Ok(Self {
            id: new_id(),
            network,
            links,
            by_origin,
            state: checkpoint.state,
            submissions: checkpoint.submissions,
        })
    }

    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        self.state.admissions.outcomes()
    }

    pub fn trip(&self, id: &TripKey) -> Option<&VehicleTrip> {
        self.state.admissions.trip(id)
    }

    /// True when no trip is scheduled, waiting or on the road right now. The
    /// clock can keep running, and a later trip makes this false again. A new
    /// submission counts until a movement reports it, even if it is invalid.
    /// For the same reason, a run is never finished before its first movement.
    pub fn finished(&self) -> bool {
        self.next_step() != Some(0)
            && self.state.admissions.exhausted()
            && self.state.traffic.iter().all(|t| t.bodies.is_empty())
    }

    /// Advance a movement with one or two workers. Both schedules consume
    /// the same admitted vehicles and collect observations in origin order.
    /// An empty road is no obstacle. Only an exhausted clock stops a run.
    pub fn advance(&mut self, workers: usize) -> Result<Value, String> {
        if !matches!(workers, 1 | 2) {
            return Err("Expected one or two workers".into());
        }
        // This small reference run stages a whole movement. A failed worker
        // cannot leave admissions or one link committed ahead of the other.
        let mut candidate = self.state.clone();
        let State {
            admissions,
            traffic,
        } = &mut candidate;
        let step = admissions.next_step().ok_or("Trip clock exhausted")?;
        let grants = admissions.advance_when(|trip| {
            traffic[self.by_origin[trip.origin.as_str()]].entry_room(trip.vehicle_type == "truck")
                >= 0
        })?;
        for id in grants {
            let (trip, vehicle) = admissions.entry(&id).ok_or("Missing granted identity")?;
            traffic[self.by_origin[trip.origin.as_str()]]
                .enter(trip.vehicle_type == "truck", vehicle);
        }
        let advance = |links: &[&Link], part: &mut [Traffic]| {
            links
                .iter()
                .zip(part)
                .filter_map(|(link, traffic)| traffic.advance(link.length_mm))
                .collect::<Vec<_>>()
        };
        let arrivals = if workers == 2 && traffic.len() > 1 {
            let middle = traffic.len() / 2;
            let (left_links, right_links) = self.links.split_at(middle);
            let (left, right) = traffic.split_at_mut(middle);
            std::thread::scope(|scope| {
                let secondary = std::thread::Builder::new()
                    .spawn_scoped(scope, || advance(right_links, right))
                    .map_err(|e| e.to_string())?;
                let mut first = advance(left_links, left);
                first.extend(secondary.join().map_err(|_| "Road worker failed")?);
                Ok::<_, String>(first)
            })?
        } else {
            advance(&self.links, traffic)
        };
        // The movement is over. A trip due at the next one can use whoever
        // arrived, and a trip due at this one was already refused.
        for vehicle in &arrivals {
            admissions.release(vehicle)?;
        }
        let vehicles: Vec<_> = self
            .links
            .iter()
            .zip(traffic.iter())
            .flat_map(|(link, traffic)| {
                traffic.bodies.iter().map(|b| {
                    json!({"vehicle_id":b.id,"origin":link.from,"front_mm":b.front,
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

fn new_id() -> String {
    format!("run_{}", Uuid::now_v7())
}

type Origins<'net> = (Vec<&'net Link>, BTreeMap<&'net str, usize>);

/// Refuse roads this version would simulate wrongly, rather than ignore a
/// lane or a connection the network describes.
fn supported(network: &RoadNetwork) -> Result<Origins<'_>, String> {
    let mut links: Vec<_> = network.links().iter().collect();
    if links.is_empty() {
        return Err("A run needs at least one link".into());
    }
    links.sort_by_key(|link| &link.from);
    let mut by_origin = BTreeMap::new();
    for (i, link) in links.iter().enumerate() {
        let key = &link.key;
        if link.lanes.len() != 1 {
            return Err(format!("Link {key} has several lanes. Runs support one"));
        }
        if !(length(true)..=i32::MAX - length(true) - CAR_SPEED).contains(&link.length_mm) {
            return Err(format!("Link {key} is too short or too long to simulate"));
        }
        if by_origin.insert(link.from.as_str(), i).is_some() {
            return Err(format!("Node {} starts more than one link", link.from));
        }
    }
    // A vehicle leaves the network at the end of its link. Allow the opposite
    // side of the same street, and refuse any road it should have continued on.
    if let Some(link) = links.iter().find(|link| {
        by_origin
            .get(link.to.as_str())
            .is_some_and(|&next| link.from == link.to || links[next].to != link.from)
    }) {
        return Err(format!(
            "Link {} leads into another link. Runs cannot continue onto it yet",
            link.key
        ));
    }
    Ok((links, by_origin))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Lane, Node};

    #[test]
    fn an_exhausted_clock_refuses_movements_and_new_trips_cleanly() -> Result<(), String> {
        let network = RoadNetwork::new(
            ["home", "work"].map(|key| Node { key: key.into() }).into(),
            vec![Link {
                key: "oak".into(),
                from: "home".into(),
                to: "work".into(),
                length_mm: 30_000,
                lanes: Lane::numbered(1),
            }],
        )?;
        let rules = RunRules {
            world: "sample".into(),
            sources: ["residents".into()].into(),
            vehicle_types: ["car".into()].into(),
            vehicles: BTreeMap::new(),
            travelers: BTreeSet::new(),
        };
        let trip = |key: &str| TripProposal {
            id: TripKey {
                source: "residents".into(),
                key: key.into(),
            },
            trip: VehicleTrip {
                origin: "home".into(),
                destination: "work".into(),
                desired_departure_time: u32::MAX,
                vehicle_type: "car".into(),
                vehicle_id: None,
                traveler_ids: vec![],
            },
        };
        let mut run = SimulationRun::new(&network, rules, 42)?;
        run.state.admissions.skip_to(u32::MAX);
        run.submit([trip("a")])?;
        assert_eq!(run.advance(1)?["step"], u32::MAX);
        assert_eq!(run.next_step(), None);
        let before = format!("{run:?}");
        let exhausted = "Trip clock exhausted";
        assert_eq!(run.advance(1), Err(exhausted.into()));
        assert_eq!(run.submit([trip("a"), trip("b")]), Err(exhausted.into()));
        run.submit([trip("a")])?;
        assert_eq!(format!("{run:?}"), before);
        Ok(())
    }
}
