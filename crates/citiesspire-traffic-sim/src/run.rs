//! One execution of traffic on a road network, from its first movement on.
//!
//! Vehicles follow the lanes their trip needs, queue back across links, take
//! turns where lanes merge and can pass a slower truck inside a link. Roads
//! cannot loop, and a driver keeps the lanes chosen at the start: there is no
//! rerouting, no signal and no lane change to reach a turn.
use crate::{
    TripKey, TripProposal, VehicleTrip,
    admission::{AdmissionBatch, Outcome, Ready, Scenario, Way},
    network::RoadNetwork,
    roads::Roads,
    traffic::{Event, LaneChange, Meter, Pose, Traffic, Vehicle},
};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use uuid::Uuid;

/// Movements per simulated second. Speeds are in mm per movement.
const STEPS_PER_SECOND: u32 = 12;

/// Nodes that share one metered rate. At most one vehicle passes per
/// movement, and a truck counts as two cars.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Gate {
    pub nodes: BTreeSet<String>,
    pub cars_per_hour: u64,
}

/// Which cars may overtake a slower truck on the next lane.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub enum Passing {
    #[default]
    Nobody,
    Everyone,
    Only(BTreeSet<TripKey>),
}

impl Passing {
    fn allows(&self, trip: &TripKey) -> bool {
        match self {
            Self::Nobody => false,
            Self::Everyone => true,
            Self::Only(trips) => trips.contains(trip),
        }
    }
}

/// What a run accepts and how it treats drivers, apart from the roads and the
/// seed. Trips cannot register a new source, vehicle type, vehicle or
/// traveler.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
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
    pub passing: Passing,
    /// Limits on trips that start at some nodes. Other trips enter whenever
    /// there is room, one per origin and movement.
    pub entry_gates: Vec<Gate>,
    /// Limits on trips that end at some nodes. Other trips leave freely.
    pub exit_gates: Vec<Gate>,
}

/// Trips that took effect at one movement, as recorded by a run.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Submission {
    /// The movement they were submitted before.
    pub at: u32,
    /// In order of delivery, which has no effect on the turns.
    pub trips: Vec<TripProposal>,
}

/// A vehicle on the road.
#[derive(Clone, Debug)]
struct Traveling {
    id: String,
    trip: TripKey,
    may_pass: bool,
}

/// Everything a movement can change. `traffic` is parallel to the pieces of
/// road.
#[derive(Clone, Debug)]
struct State {
    admissions: AdmissionBatch,
    traffic: Vec<Traffic>,
    entrances: Vec<Meter>,
    /// By vehicle number.
    traveling: BTreeMap<u32, Traveling>,
}

/// The parts of the rules a movement reads.
#[derive(Clone, Debug, PartialEq, Eq)]
struct Controls {
    passing: Passing,
    entry_gates: Vec<Gate>,
    exit_gates: Vec<Gate>,
}

/// An immutable in-process snapshot. Includes pending requests, reservations,
/// positions, identities, time, the seed, the rules and the record of
/// submissions. It names the network it needs, and captures neither the
/// worker layout nor the run's ID.
#[derive(Clone, Debug)]
pub struct Checkpoint {
    network: String,
    controls: Controls,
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
    roads: Roads<'net>,
    /// Entry gate of each origin that has one.
    entry_gate: BTreeMap<String, usize>,
    controls: Controls,
    state: State,
    submissions: Vec<Submission>,
    latest: Movement,
    /// An internal failure during a movement. The state is no longer whole.
    failure: Option<String>,
}

/// One lane of the network, as [`Movement`] numbers them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct LaneRef<'net> {
    pub link: &'net str,
    pub lane: u8,
}

/// What one movement did. Lanes are indices into [`SimulationRun::lanes`] and
/// vehicles are numbered for as long as they are on the road. See
/// [`SimulationRun::on_road`].
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Movement {
    pub step: u32,
    /// Everyone still on the road, by lane, front to back.
    pub vehicles: Vec<Pose>,
    /// Entries, then crossings and exits.
    pub events: Vec<Event>,
    pub lane_changes: Vec<LaneChange>,
    /// IDs of the vehicles that arrived.
    pub arrivals: Vec<String>,
}

impl<'net> SimulationRun<'net> {
    /// Start a run with no trips yet. Fails if this version cannot move
    /// traffic on the network or under the rules.
    pub fn new(network: &'net RoadNetwork, rules: RunRules, seed: i64) -> Result<Self, String> {
        if rules
            .vehicle_types
            .iter()
            .any(|v| !matches!(v.as_str(), "car" | "truck"))
        {
            return Err("Vehicle types must be car or truck".into());
        }
        let controls = Controls {
            passing: rules.passing,
            entry_gates: rules.entry_gates,
            exit_gates: rules.exit_gates,
        };
        let roads = Roads::new(network, &controls.exit_gates)?;
        let names = |nodes: &mut dyn Iterator<Item = &str>| nodes.map(str::to_owned).collect();
        let origins: BTreeSet<_> = names(&mut roads.origins());
        let entry_gate = gate_of(&controls.entry_gates, &origins)?;
        let admissions = AdmissionBatch::open(Scenario {
            world: rules.world,
            seed,
            steps_per_second: STEPS_PER_SECOND,
            sources: rules.sources,
            origins,
            destinations: names(&mut roads.destinations()),
            vehicle_types: rules.vehicle_types,
            vehicles: rules.vehicles,
            travelers: rules.travelers,
        })?;
        let traffic = roads
            .pieces
            .iter()
            .map(|piece| Traffic::new(piece.map.clone(), &piece.exit_rates))
            .collect::<Result<_, _>>()?;
        let meters = controls.entry_gates.iter();
        Ok(Self {
            id: new_id(),
            network,
            state: State {
                admissions,
                traffic,
                entrances: meters.map(|gate| Meter::new(gate.cars_per_hour)).collect(),
                traveling: BTreeMap::new(),
            },
            roads,
            entry_gate,
            controls,
            submissions: Vec::new(),
            latest: Movement::default(),
            failure: None,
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
    /// Each trip takes the shortest way to its destination. If several lanes
    /// are equally short, a draw from the seed and the trip's key picks one.
    ///
    /// Submitting an identical trip again changes nothing, even after it has
    /// departed. An error also changes nothing. It reports a malformed trip, a
    /// new trip that asks to depart before [`Self::next_step`], or a changed
    /// version of a trip submitted before an earlier movement. A trip the run
    /// cannot serve is not an error: read its rejection in [`Self::outcomes`].
    pub fn submit(&mut self, trips: impl IntoIterator<Item = TripProposal>) -> Result<(), String> {
        let next = self.next_step();
        let seed = self.seed();
        let State {
            admissions,
            traffic,
            ..
        } = &mut self.state;
        let roads = &self.roads;
        let changed = admissions.submit(trips, |id, trip| {
            let key = [id.source.as_str(), id.key.as_str()];
            let found = roads.route(&trip.origin, &trip.destination, seed, key)?;
            let route = traffic[found.piece].add_route(&found.lanes).ok()?;
            Some(Way {
                piece: found.piece,
                route,
            })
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
            controls: self.controls.clone(),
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
        let controls = checkpoint.controls;
        let roads = Roads::new(network, &controls.exit_gates)?;
        let origins = roads.origins().map(str::to_owned).collect();
        Ok(Self {
            id: new_id(),
            network,
            roads,
            entry_gate: gate_of(&controls.entry_gates, &origins)?,
            controls,
            state: checkpoint.state,
            submissions: checkpoint.submissions,
            latest: Movement::default(),
            failure: None,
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
            && self.state.traveling.is_empty()
    }

    /// Every lane of the network, in the order [`Movement`] numbers them.
    pub fn lanes(&self) -> impl Iterator<Item = LaneRef<'net>> + '_ {
        let places = self.roads.pieces.iter().flat_map(|piece| &piece.places);
        places.map(|place| LaneRef {
            link: &place.link.key,
            lane: place.lane,
        })
    }

    /// The trip and vehicle ID behind a number on the road.
    pub fn on_road(&self, number: u32) -> Option<(&TripKey, &str)> {
        let vehicle = self.state.traveling.get(&number)?;
        Some((&vehicle.trip, &vehicle.id))
    }

    /// Advance a movement and describe the whole turn, including the outcome
    /// of every trip so far. [`Self::step`] does the same work without
    /// building the description.
    pub fn advance(&mut self, workers: usize) -> Result<Value, String> {
        self.step(workers)?;
        self.report()
    }

    /// Advance a movement with one or two workers. Separate pieces of road
    /// never affect one another, so the workers can share them out. The result
    /// is the same either way. An empty road is no obstacle. Only an exhausted
    /// clock stops a run.
    ///
    /// Refusing the call leaves the run unchanged. If a movement itself fails,
    /// the run cannot continue. Restore a checkpoint instead.
    pub fn step(&mut self, workers: usize) -> Result<&Movement, String> {
        if !matches!(workers, 1 | 2) {
            return Err("Expected one or two workers".into());
        }
        if let Some(why) = &self.failure {
            return Err(format!("This run failed earlier: {why}"));
        }
        if self.next_step().is_none() {
            return Err("Trip clock exhausted".into());
        }
        if let Err(why) = self.movement(workers) {
            self.failure = Some(why.clone());
            return Err(why);
        }
        Ok(&self.latest)
    }

    fn movement(&mut self, workers: usize) -> Result<(), String> {
        let mut latest = std::mem::take(&mut self.latest);
        latest.vehicles.clear();
        latest.events.clear();
        latest.lane_changes.clear();
        latest.arrivals.clear();
        latest.step = self.enter(&mut latest.events)?;
        let moved = self.move_traffic(latest.step, workers)?;
        let mut first = 0;
        for (piece, moved) in self.roads.pieces.iter().zip(moved) {
            // Number lanes across the pieces.
            latest
                .vehicles
                .extend(moved.poses.into_iter().map(|p| Pose {
                    lane: first + p.lane,
                    ..p
                }));
            latest.events.extend(moved.events.iter().map(|&e| match e {
                Event::Transfer(vehicle, lane) => Event::Transfer(vehicle, first + lane),
                other => other,
            }));
            latest
                .lane_changes
                .extend(moved.changes.into_iter().map(|c| LaneChange {
                    from: first + c.from,
                    to: first + c.to,
                    ..c
                }));
            first += piece.places.len();
        }
        // The movement is over. A trip due at the next one can use whoever
        // arrived, and a trip due at this one was already refused.
        for event in &latest.events {
            if let Event::Exit(number) = event {
                let vehicle = self.state.traveling.remove(number);
                let id = vehicle.ok_or("Unknown arrival")?.id;
                self.state.admissions.release(&id)?;
                latest.arrivals.push(id);
            }
        }
        self.latest = latest;
        Ok(())
    }

    /// Open the movement and let vehicles onto the road.
    fn enter(&mut self, events: &mut Vec<Event>) -> Result<u32, String> {
        let State {
            admissions,
            traffic,
            entrances,
            traveling,
        } = &mut self.state;
        let step = admissions.begin()?;
        let clock = u64::from(step);
        let mut granted = Vec::new();
        // The earliest trip with room goes first through each gate. A blocked
        // origin does not hold up the others.
        let mut through: Vec<Option<(u32, &TripKey)>> = vec![None; entrances.len()];
        for (at, id, ready) in admissions.heads() {
            let truck = ready.trip.vehicle_type == "truck";
            let road = &traffic[ready.way.piece];
            if road.entry_room(road.start(ready.way.route)?, truck) < 0 {
                continue;
            }
            match self.entry_gate.get(&ready.trip.origin) {
                None => granted.push((at, id.clone())),
                Some(&gate) if entrances[gate].open(clock) => {
                    let first = &mut through[gate];
                    if first.is_none_or(|other| (at, id) < other) {
                        *first = Some((at, id));
                    }
                }
                Some(_) => {}
            }
        }
        for (gate, first) in through.into_iter().enumerate() {
            if let Some((at, id)) = first {
                let ready = admissions.ready(id).ok_or("Missing waiting trip")?;
                entrances[gate].serve(clock, ready.trip.vehicle_type == "truck");
                granted.push((at, id.clone()));
            }
        }
        for id in admissions.admit(granted)? {
            let Ready {
                trip,
                vehicle,
                number,
                way,
            } = admissions.ready(&id).ok_or("Missing granted trip")?;
            traffic[way.piece].enter(Vehicle {
                number,
                truck: trip.vehicle_type == "truck",
                route: way.route,
            })?;
            events.push(Event::Admit(number));
            traveling.insert(
                number,
                Traveling {
                    id: vehicle.to_owned(),
                    may_pass: self.controls.passing.allows(&id),
                    trip: id,
                },
            );
        }
        Ok(step)
    }

    fn move_traffic(&mut self, step: u32, workers: usize) -> Result<Vec<Moved>, String> {
        let traveling = &self.state.traveling;
        let may_pass = |number: u32| traveling.get(&number).is_some_and(|v| v.may_pass);
        let anyone = self.controls.passing != Passing::Nobody;
        let run = |part: &mut [Traffic]| {
            part.iter_mut()
                .map(|traffic| {
                    let mut moved = Moved::default();
                    let permission: Option<&dyn Fn(u32) -> bool> = anyone.then_some(&may_pass);
                    traffic.step(
                        u64::from(step),
                        permission,
                        &mut moved.poses,
                        &mut moved.events,
                    )?;
                    moved.changes.extend_from_slice(traffic.lane_changes());
                    // Report by lane, front to back.
                    moved
                        .poses
                        .sort_unstable_by_key(|p| (p.lane, std::cmp::Reverse(p.front)));
                    Ok::<_, String>(moved)
                })
                .collect::<Result<Vec<_>, _>>()
        };
        let traffic = &mut self.state.traffic[..];
        if workers == 1 || traffic.len() == 1 {
            return run(traffic);
        }
        let middle = traffic.len() / 2;
        let (left, right) = traffic.split_at_mut(middle);
        std::thread::scope(|scope| {
            let secondary = std::thread::Builder::new()
                .spawn_scoped(scope, || run(right))
                .map_err(|e| e.to_string())?;
            let mut moved = run(left)?;
            moved.extend(secondary.join().map_err(|_| "Road worker failed")??);
            Ok(moved)
        })
    }

    fn report(&self) -> Result<Value, String> {
        let admissions = &self.state.admissions;
        let Movement {
            step,
            vehicles,
            lane_changes,
            arrivals,
            ..
        } = &self.latest;
        let places: Vec<_> = self.roads.pieces.iter().flat_map(|p| &p.places).collect();
        let id = |number: u32| self.on_road(number).map(|v| v.1).ok_or("Unknown vehicle");
        let vehicles = vehicles
            .iter()
            .map(|pose| {
                let place = places[pose.lane];
                let mut row = json!({"vehicle_id":id(pose.vehicle)?,"front_mm":pose.front,
                    "speed_mm_per_step":pose.speed});
                if self.roads.simple {
                    row["origin"] = json!(place.link.from);
                } else {
                    row["link"] = json!(place.link.key);
                    row["lane"] = json!(place.lane);
                }
                Ok(row)
            })
            .collect::<Result<Vec<_>, String>>()?;
        let outcomes: Vec<_> = admissions.outcomes().map(|o| o.to_value()).collect();
        let mut turn = json!({
            "schema":"citiesspire.road-step.v1", "step":step, "seed":admissions.seed(),
            "creations":admissions.creations(*step), "outcomes":outcomes,
            "vehicles":vehicles, "arrivals":arrivals
        });
        // One single-lane link per origin says where a vehicle is. Anything
        // more needs the link and lane, which is version 2.
        if !self.roads.simple {
            let changes = lane_changes
                .iter()
                .map(|change| {
                    let from = places[change.from];
                    Ok(
                        json!({"vehicle_id":id(change.vehicle)?,"link":from.link.key,
                        "from_lane":from.lane,"to_lane":places[change.to].lane,
                        "event":if change.start {"start"} else {"finish"}}),
                    )
                })
                .collect::<Result<Vec<_>, String>>()?;
            turn["schema"] = json!("citiesspire.road-step.v2");
            turn["lane_changes"] = json!(changes);
        }
        Ok(turn)
    }
}

/// What one movement did on one piece of road.
#[derive(Default)]
struct Moved {
    poses: Vec<Pose>,
    events: Vec<Event>,
    changes: Vec<LaneChange>,
}

/// The gate of each node, if every gate is valid.
pub(crate) fn gate_of(
    gates: &[Gate],
    known: &BTreeSet<String>,
) -> Result<BTreeMap<String, usize>, String> {
    let mut out = BTreeMap::new();
    for (i, gate) in gates.iter().enumerate() {
        if gate.cars_per_hour == 0 || gate.nodes.is_empty() {
            return Err("A gate needs a rate and at least one node".into());
        }
        for node in &gate.nodes {
            if !known.contains(node) {
                return Err(format!("A gate names unused node {node:?}"));
            }
            if out.insert(node.clone(), i).is_some() {
                return Err(format!("Node {node} has two gates"));
            }
        }
    }
    Ok(out)
}

fn new_id() -> String {
    format!("run_{}", Uuid::now_v7())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Lane, Link, Node};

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
            ..Default::default()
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
