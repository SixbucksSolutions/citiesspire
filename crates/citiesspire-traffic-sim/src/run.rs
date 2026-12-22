//! One execution of traffic on a road network, from its first movement on.
//!
//! Vehicles follow the lanes their trip needs, queue back across links, take
//! turns where lanes merge and can pass a slower truck inside a link. Roads
//! cannot loop, and a driver keeps the lanes chosen at the start: there is no
//! rerouting, no signal and no lane change to reach a turn.
use crate::{
    NetworkId, NodeId, RunId, TravelerId, TripKey, TripProposal, VehicleId, VehicleTrip,
    admission::{AdmissionBatch, Outcome, Ready, Scenario, Waiting, Way},
    network::{Link, RoadNetwork},
    roads::{Place, Roads},
    traffic::{Decision, Event, LaneChange, Meter, Pass, Pose, Traffic, Vehicle},
};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::mpsc::{Receiver, SyncSender, sync_channel},
};

/// Movements per simulated second. Speeds are in mm per movement.
const STEPS_PER_SECOND: u32 = 12;

/// Nodes that share one metered rate. At most one vehicle passes per
/// movement, and a truck counts as two cars.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Gate {
    pub nodes: BTreeSet<NodeId>,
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
    pub vehicles: BTreeMap<VehicleId, String>,
    pub travelers: BTreeSet<TravelerId>,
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
    /// By key.
    pub trips: Vec<TripProposal>,
}

/// A vehicle on the road.
#[derive(Clone, Debug)]
struct Traveling {
    id: VehicleId,
    trip: TripKey,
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
    network: NetworkId,
    controls: Controls,
    state: State,
    /// Why the run it came from had already failed, if it had.
    failure: Option<String>,
}

/// One execution on a [`RoadNetwork`], with exactly one seed. The run holds
/// the clock, the trips and every vehicle. It only reads the network, so
/// several runs can share the same roads. Callers choose when to step and
/// observe.
#[derive(Debug)]
pub struct SimulationRun<'net> {
    id: RunId,
    network: &'net RoadNetwork,
    roads: Roads<'net>,
    /// Entry gate of each origin that has one.
    entry_gate: BTreeMap<NodeId, u16>,
    controls: Controls,
    state: State,
    /// Trips to explain through [`Movement::decisions`].
    watched: BTreeSet<TripKey>,
    latest: Movement,
    /// Reused between movements, one per piece of road.
    moved: Vec<Moved>,
    /// The second worker's poses, kept for its next movement.
    others: Vec<Pose>,
    crew: Option<Crew>,
    /// An internal failure during a movement. The state is no longer whole.
    failure: Option<String>,
}

/// One lane of the network, as [`Movement`] numbers them.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct LaneRef<'net> {
    pub link: &'net Link,
    pub lane: u8,
}

/// What one movement did. Lanes are indices into [`SimulationRun::lanes`] and
/// vehicles are numbered for as long as they are on the road. See
/// [`SimulationRun::on_road`].
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Movement {
    pub step: u32,
    /// Everyone still on the road. Vehicles in one lane are together, front
    /// to back, except that one crossing a boundary keeps its old place.
    pub vehicles: Vec<Pose>,
    /// Entries, then crossings and exits.
    pub events: Vec<Event>,
    /// The trip of each vehicle that entered.
    pub entries: Vec<(u32, TripKey)>,
    pub lane_changes: Vec<LaneChange>,
    /// Passes under way after this movement.
    pub passes: Vec<Pass>,
    /// Why each watched vehicle on the road moved as it did.
    pub decisions: Vec<Decision>,
    /// How many stand still.
    pub stopped: usize,
    /// IDs of the vehicles that arrived.
    pub arrivals: Vec<VehicleId>,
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
        let entry_gate = gate_of(&controls.entry_gates, &roads.origins())?;
        let nodes = network.nodes().iter();
        let names = nodes.filter_map(|node| Some((node.name.clone()?, node.id)));
        let admissions = AdmissionBatch::open(Scenario {
            world: rules.world,
            seed,
            steps_per_second: STEPS_PER_SECOND,
            sources: rules.sources,
            names: names.collect(),
            origins: roads.origins(),
            destinations: roads.destinations(),
            vehicle_types: rules.vehicle_types,
            vehicles: rules.vehicles,
            travelers: rules.travelers,
        })?;
        let mut first = 0;
        let traffic = roads
            .pieces
            .iter()
            .map(|piece| {
                let mut traffic = Traffic::new(piece.map.clone(), &piece.exit_rates)?;
                traffic.number_from(first);
                first += piece.places.len();
                Ok::<_, String>(traffic)
            })
            .collect::<Result<_, _>>()?;
        let meters = controls.entry_gates.iter();
        Ok(Self {
            id: RunId::now(),
            network,
            state: State {
                admissions,
                traffic,
                entrances: meters
                    .map(|gate| Meter::new(gate.cars_per_hour))
                    .collect::<Result<_, _>>()?,
                traveling: BTreeMap::new(),
            },
            roads,
            entry_gate,
            controls,
            watched: BTreeSet::new(),
            latest: Movement::default(),
            moved: Vec::new(),
            others: Vec::new(),
            crew: None,
            failure: None,
        })
    }

    /// Unique to this run. It identifies the run and
    /// nothing in the simulation is derived from it. Committed turns and
    /// checkpoints leave it out, so equal runs stay byte for byte equal.
    pub fn id(&self) -> RunId {
        self.id
    }

    pub fn seed(&self) -> i64 {
        self.state.admissions.seed()
    }

    pub fn network(&self) -> &'net RoadNetwork {
        self.network
    }

    /// Hand the run trips at any time between movements, all at once or in
    /// parts. They take effect at the next movement. Between two movements,
    /// neither the parts nor their order affects the turns or the record in
    /// [`Self::submissions`].
    ///
    /// A trip says where it starts and ends with a node's ID or its unique name.
    /// It takes the shortest way to its destination. If several lanes
    /// are equally short, a draw from the seed and the trip's key picks one.
    ///
    /// Submitting an identical trip again changes nothing, even after it has
    /// departed. An error also changes nothing. It reports a malformed trip, a
    /// new trip that asks to depart before [`Self::next_step`], or a changed
    /// version of a trip submitted before an earlier movement. A trip the run
    /// cannot serve is not an error: read its rejection in [`Self::outcomes`].
    pub fn submit(&mut self, trips: impl IntoIterator<Item = TripProposal>) -> Result<(), String> {
        self.check()?;
        let seed = self.seed();
        let State {
            admissions,
            traffic,
            ..
        } = &mut self.state;
        let (roads, entry_gate) = (&self.roads, &self.entry_gate);
        admissions.submit(trips, |id, trip| {
            let key = [id.source.as_str(), id.key.as_str()];
            let (origin, destination) = (trip.origin.node()?, trip.destination.node()?);
            let found = roads.route(origin, destination, seed, key)?;
            let route = traffic[found.piece].add_route(&found.lanes).ok()?;
            Some(Way {
                piece: u32::try_from(found.piece).ok()?,
                route: u32::try_from(route).ok()?,
                start: u32::try_from(found.lanes[0]).ok()?,
                entry_gate: entry_gate.get(&origin).copied(),
            })
        })
    }

    /// Every submitted trip that changed this run, grouped by movement in
    /// ascending order. Submit each group before the same movement of a fresh
    /// run on the same network, rules and seed, and its turns are identical.
    ///
    /// Includes rejected trips and the versions that made a key conflict.
    /// Retries that changed nothing are left out. A restored run keeps the
    /// record from the start of the original.
    ///
    /// Builds the record from the trips the run holds, so keep the result
    /// rather than asking again.
    pub fn submissions(&self) -> Vec<Submission> {
        let groups = self.state.admissions.submitted().into_iter();
        groups.map(|(at, trips)| Submission { at, trips }).collect()
    }

    /// The movement the next [`Self::advance`] performs, and the earliest
    /// departure a new trip can ask for. None when the clock is exhausted.
    pub fn next_step(&self) -> Option<u32> {
        self.state.admissions.next_step()
    }

    pub fn checkpoint(&self) -> Checkpoint {
        Checkpoint {
            network: self.network.id(),
            controls: self.controls.clone(),
            state: self.state.clone(),
            failure: self.failure.clone(),
        }
    }

    /// Continue from a checkpoint as a new run, with its own ID, on the same
    /// network. Refuses a checkpoint taken after the run had failed.
    pub fn restore(network: &'net RoadNetwork, checkpoint: Checkpoint) -> Result<Self, String> {
        if let Some(why) = &checkpoint.failure {
            return Err(format!("Checkpoint was taken after a failure: {why}"));
        }
        if checkpoint.network != network.id() {
            return Err(format!(
                "Checkpoint needs {}, not {}",
                checkpoint.network,
                network.id()
            ));
        }
        let controls = checkpoint.controls;
        let roads = Roads::new(network, &controls.exit_gates)?;
        let entry_gate = gate_of(&controls.entry_gates, &roads.origins())?;
        Ok(Self {
            id: RunId::now(),
            network,
            roads,
            entry_gate,
            controls,
            state: checkpoint.state,
            watched: BTreeSet::new(),
            latest: Movement::default(),
            moved: Vec::new(),
            others: Vec::new(),
            crew: None,
            failure: None,
        })
    }

    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        self.state.admissions.outcomes()
    }

    /// The trip as submitted, with the names of known nodes replaced by IDs.
    pub fn trip(&self, id: &TripKey) -> Option<VehicleTrip> {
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
            link: place.link,
            lane: place.lane,
        })
    }

    /// Explain every movement of a trip that has not entered yet. One trip can
    /// be watched at a time on each piece of road. Watching never changes
    /// traffic, and a restored run starts with nothing watched.
    pub fn watch(&mut self, trip: TripKey) {
        self.watched.insert(trip);
    }

    /// Jump the clock over an empty road, to a movement before which no trip is
    /// due. Everything after it is the same as if each movement had run.
    pub fn skip_to(&mut self, step: u32) -> Result<(), String> {
        self.check()?;
        if !self.state.traveling.is_empty() {
            return Err("There is still traffic on the road".into());
        }
        self.state.admissions.skip_to(step)?;
        for traffic in &mut self.state.traffic {
            traffic.skip_to(u64::from(step))?;
        }
        Ok(())
    }

    /// A failed run has lost part of its state and refuses more work.
    fn check(&self) -> Result<(), String> {
        match &self.failure {
            Some(why) => Err(format!("This run failed earlier: {why}")),
            None => Ok(()),
        }
    }

    /// The most recent movement.
    pub fn latest(&self) -> &Movement {
        &self.latest
    }

    /// Whether a trip has entered the road, even if it has since arrived.
    pub fn has_entered(&self, trip: &TripKey) -> bool {
        self.state.admissions.has_entered(trip)
    }

    /// Every pass that could safely begin at the next movement, with or
    /// without permission. Several can want the same space.
    pub fn opportunities(&self) -> Vec<Pass> {
        let step = u64::from(self.next_step().unwrap_or(u32::MAX));
        let mut out = Vec::new();
        self.each_piece(|i, first| {
            let found = self.state.traffic[i].opportunities(step, true);
            out.extend(found.into_iter().map(|pass| pass.shift(first)));
        });
        out
    }

    /// Visit each piece of road with the number of its first lane.
    fn each_piece(&self, mut visit: impl FnMut(usize, usize)) {
        let mut first = 0;
        for (i, piece) in self.roads.pieces.iter().enumerate() {
            visit(i, first);
            first += piece.places.len();
        }
    }

    /// The trip and vehicle ID behind a number on the road.
    pub fn on_road(&self, number: u32) -> Option<(&TripKey, VehicleId)> {
        let vehicle = self.state.traveling.get(&number)?;
        Some((&vehicle.trip, vehicle.id))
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
    /// the run cannot continue. Restore a checkpoint taken before it instead.
    pub fn step(&mut self, workers: usize) -> Result<&Movement, String> {
        if !matches!(workers, 1 | 2) {
            return Err("Expected one or two workers".into());
        }
        self.check()?;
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
        latest.entries.clear();
        latest.lane_changes.clear();
        latest.passes.clear();
        latest.decisions.clear();
        latest.arrivals.clear();
        latest.stopped = 0;
        latest.step = self.enter(&mut latest.events, &mut latest.entries)?;
        self.move_traffic(latest.step, workers, &mut latest.vehicles)?;
        self.each_piece(|i, first| {
            // Number lanes across the pieces.
            let (moved, traffic) = (&self.moved[i], &self.state.traffic[i]);
            latest.events.extend(moved.events.iter().map(|&e| match e {
                Event::Transfer(vehicle, lane) => Event::Transfer(vehicle, first + lane),
                other => other,
            }));
            let changes = traffic.lane_changes().iter();
            latest.lane_changes.extend(changes.map(|c| LaneChange {
                from: first + c.from,
                to: first + c.to,
                ..*c
            }));
            let passes = traffic.passes().iter();
            latest.passes.extend(passes.map(|pass| pass.shift(first)));
            let place = |(leg, lane, front, speed)| (leg, first + lane, front, speed);
            latest
                .decisions
                .extend(traffic.decision().map(|d| Decision {
                    before: d.before.map(place),
                    after: d.after.map(place),
                    ..d
                }));
            latest.stopped += moved.stopped;
        });
        // The movement is over. A trip due at the next one can use whoever
        // arrived, and a trip due at this one was already refused.
        for event in &latest.events {
            if let Event::Exit(number) = event {
                let vehicle = self.state.traveling.remove(number);
                let id = vehicle.ok_or("Unknown arrival")?.id;
                self.state.admissions.release(id)?;
                latest.arrivals.push(id);
            }
        }
        self.latest = latest;
        Ok(())
    }

    /// Open the movement and let vehicles onto the road.
    fn enter(
        &mut self,
        events: &mut Vec<Event>,
        entries: &mut Vec<(u32, TripKey)>,
    ) -> Result<u32, String> {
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
        let mut through: Vec<Option<&Waiting>> = vec![None; entrances.len()];
        for waiting in admissions.heads() {
            let way = waiting.way;
            let gate = way.entry_gate.map(usize::from);
            if gate.is_some_and(|gate| !entrances[gate].open(clock))
                || traffic[way.piece as usize].entry_room(way.start as usize, waiting.truck) < 0
            {
                continue;
            }
            let Some(gate) = gate else {
                granted.push(waiting.trip);
                continue;
            };
            let first = &mut through[gate];
            if first.is_none_or(|other| admissions.before(waiting, other)) {
                *first = Some(waiting);
            }
        }
        for (gate, first) in through.into_iter().enumerate() {
            if let Some(waiting) = first {
                entrances[gate].serve(clock, waiting.truck);
                granted.push(waiting.trip);
            }
        }
        for position in admissions.admit(granted)? {
            let Ready {
                id,
                truck,
                vehicle,
                number,
                way,
            } = admissions.ready(position).ok_or("Missing granted trip")?;
            let road = &mut traffic[way.piece as usize];
            if self.watched.contains(&id) {
                road.watch(number);
            }
            road.enter(Vehicle {
                number,
                truck,
                route: way.route as usize,
                may_pass: self.controls.passing.allows(&id),
            })?;
            entries.push((number, id.clone()));
            events.push(Event::Admit(number));
            let trip = Traveling {
                id: vehicle,
                trip: id,
            };
            traveling.insert(number, trip);
        }
        Ok(step)
    }

    fn move_traffic(
        &mut self,
        step: u32,
        workers: usize,
        poses: &mut Vec<Pose>,
    ) -> Result<(), String> {
        let traffic = &mut self.state.traffic;
        self.moved.resize_with(traffic.len(), Moved::default);
        if workers == 1 || traffic.len() == 1 {
            return move_all(traffic, &mut self.moved, poses, step);
        }
        let crew = match &mut self.crew {
            Some(crew) => crew,
            none => none.insert(Crew::new()?),
        };
        let middle = traffic.len() / 2;
        let share = Share {
            step,
            traffic: traffic.split_off(middle),
            moved: self.moved.split_off(middle),
            poses: std::mem::take(&mut self.others),
        };
        crew.start(share)?;
        let own = move_all(traffic, &mut self.moved, poses, step);
        // Take the other half back before reporting a failure in this one.
        let share = crew.finish()?;
        traffic.extend(share.traffic);
        self.moved.extend(share.moved);
        poses.extend_from_slice(&share.poses);
        self.others = share.poses;
        own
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
        let nodes = self.network.nodes().iter();
        let nodes: BTreeMap<_, _> = nodes.map(|node| (node.id, node.label())).collect();
        // Describe vehicles by lane, front to back. People read this, so lanes
        // come in the order of their names.
        let mut vehicles = vehicles.clone();
        vehicles.sort_by_cached_key(|pose| {
            let Place { link, lane } = places[pose.lane];
            let ahead = std::cmp::Reverse(pose.front);
            (&nodes[&link.from], link.label(), lane, ahead)
        });
        let vehicles = vehicles
            .iter()
            .map(|pose| {
                let place = places[pose.lane];
                let mut row = json!({"vehicle_id":id(pose.vehicle)?,"front_mm":pose.front,
                    "speed_mm_per_step":pose.speed});
                if self.roads.simple {
                    row["origin"] = json!(nodes[&place.link.from]);
                } else {
                    row["link"] = json!(place.link.label());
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
                        json!({"vehicle_id":id(change.vehicle)?,"link":from.link.label(),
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
#[derive(Debug, Default)]
struct Moved {
    events: Vec<Event>,
    stopped: usize,
}

fn move_all(
    traffic: &mut [Traffic],
    moved: &mut [Moved],
    poses: &mut Vec<Pose>,
    step: u32,
) -> Result<(), String> {
    for (traffic, moved) in traffic.iter_mut().zip(moved) {
        moved.events.clear();
        moved.stopped = traffic.step(u64::from(step), poses, &mut moved.events)?;
    }
    Ok(())
}

/// The pieces of road one worker moves.
struct Share {
    step: u32,
    traffic: Vec<Traffic>,
    moved: Vec<Moved>,
    poses: Vec<Pose>,
}

/// A second worker that lives as long as the run. It holds its share of the
/// road only while a movement is under way.
#[derive(Debug)]
struct Crew {
    work: SyncSender<Share>,
    done: Receiver<Result<Share, String>>,
}

impl Crew {
    fn new() -> Result<Self, String> {
        let (work, todo) = sync_channel::<Share>(1);
        let (reply, done) = sync_channel(1);
        // The thread ends when the run drops its end of the channel.
        std::thread::Builder::new()
            .name("traffic".into())
            .spawn(move || {
                while let Ok(mut share) = todo.recv() {
                    share.poses.clear();
                    let result = move_all(
                        &mut share.traffic,
                        &mut share.moved,
                        &mut share.poses,
                        share.step,
                    );
                    if reply.send(result.map(|()| share)).is_err() {
                        break;
                    }
                }
            })
            .map_err(|e| e.to_string())?;
        Ok(Self { work, done })
    }

    fn start(&self, share: Share) -> Result<(), String> {
        self.work
            .send(share)
            .map_err(|_| "Road worker stopped".into())
    }

    fn finish(&self) -> Result<Share, String> {
        self.done.recv().map_err(|_| "Road worker failed")?
    }
}

/// The gate of each node, if every gate is valid.
pub(crate) fn gate_of(
    gates: &[Gate],
    known: &BTreeSet<NodeId>,
) -> Result<BTreeMap<NodeId, u16>, String> {
    let mut out = BTreeMap::new();
    for (i, gate) in gates.iter().enumerate() {
        let i = u16::try_from(i).map_err(|_| "Too many gates")?;
        if gate.nodes.is_empty() {
            return Err("A gate needs at least one node".into());
        }
        for &node in &gate.nodes {
            if !known.contains(&node) {
                return Err(format!("A gate uses {node}, which no trip can use"));
            }
            if out.insert(node, i).is_some() {
                return Err(format!("{node} has two gates"));
            }
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Lane, LinkId, Node};

    const MAP: &str = "town";

    #[test]
    fn an_exhausted_clock_refuses_movements_and_new_trips_cleanly() -> Result<(), String> {
        let network = RoadNetwork::new(
            ["home", "work"].map(|name| Node::named(MAP, name)).into(),
            vec![Link {
                id: LinkId::named(MAP, "oak"),
                name: Some("oak".into()),
                from: NodeId::named(MAP, "home"),
                to: NodeId::named(MAP, "work"),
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
        run.skip_to(u32::MAX)?;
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

    #[test]
    fn a_failed_movement_leaves_nothing_to_continue_from() -> Result<(), String> {
        let link = |key: &str, from: &str, to: &str| Link {
            id: LinkId::named(MAP, key),
            name: Some(key.into()),
            from: NodeId::named(MAP, from),
            to: NodeId::named(MAP, to),
            length_mm: 300_000,
            lanes: Lane::numbered(1),
        };
        let network = RoadNetwork::new(
            ["a", "b", "c", "d"]
                .map(|name| Node::named(MAP, name))
                .into(),
            vec![link("p", "a", "b"), link("q", "c", "d")],
        )?;
        for broken in 0..2 {
            for workers in [1, 2] {
                let mut run = SimulationRun::new(
                    &network,
                    RunRules {
                        world: "sample".into(),
                        ..Default::default()
                    },
                    42,
                )?;
                run.step(workers)?;
                // One piece of road has lost track of time.
                run.state.traffic[broken].step(1, &mut vec![], &mut vec![])?;
                assert!(run.step(workers).is_err());
                assert!(run.step(1).is_err() && run.skip_to(9).is_err());
                assert!(run.submit([]).is_err());
                assert!(SimulationRun::restore(&network, run.checkpoint()).is_err());
            }
        }
        Ok(())
    }
}
