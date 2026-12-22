//! Engine side of the VehicleTrip contract. See docs/vehicle-trip.md.
//! An [`AdmissionBatch`] on its own is the closed batch. A run keeps one open.
//! The example entry rule grants one vehicle per open origin per movement.
//! Logical identity is claimed at the desired time, even when entry must wait.
use crate::{Endpoint, NodeId, TravelerId, TripKey, TripProposal, VehicleId, VehicleTrip};
use citiesspire_traffic_trip::is_token;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet, VecDeque},
    sync::Arc,
};

/// The scenario supplies these references once. The producer cannot register
/// a new location, traveler or existing vehicle by submitting a trip.
#[derive(Clone, Debug)]
pub struct Scenario {
    pub world: String,
    pub seed: i64,
    pub steps_per_second: u32,
    pub sources: BTreeSet<String>,
    /// Unique names of nodes, which trips can use in place of IDs.
    pub names: BTreeMap<String, NodeId>,
    pub origins: BTreeSet<NodeId>,
    pub destinations: BTreeSet<NodeId>,
    pub vehicle_types: BTreeSet<String>,
    pub vehicles: BTreeMap<VehicleId, String>,
    pub travelers: BTreeSet<TravelerId>,
}

impl Scenario {
    fn validate(&self) -> Result<(), String> {
        if self.seed.unsigned_abs() >= 1_u64 << 53
            || self.steps_per_second == 0
            || !is_token(&self.world)
            || [&self.sources, &self.vehicle_types]
                .into_iter()
                .flatten()
                .chain(self.names.keys())
                .any(|s| !is_token(s))
            // Text that reads as an ID would be taken for one.
            || self.names.keys().any(|name| name.parse::<NodeId>().is_ok())
            || self
                .vehicles
                .values()
                .any(|kind| !self.vehicle_types.contains(kind))
        {
            return Err("Invalid trip scenario clock, seed or registry".into());
        }
        Ok(())
    }
}

/// Existing vehicles, each with the number of its type, and travelers. They
/// never change during a run, so copies of a batch share them.
#[derive(Clone, Debug)]
struct Registry {
    vehicles: Arc<BTreeMap<VehicleId, u32>>,
    travelers: Arc<BTreeSet<TravelerId>>,
}

/// A string table: text that many trips repeat is stored once and named by
/// number. Look a number up with [`Names::text`]. Numbers follow first use, so
/// they MUST NOT set an order or be compared with another batch's numbers.
///
/// Memory (#0145): every trip would otherwise hold its own copy of its source
/// and vehicle type. This saves about 50 MiB on the Bay Bridge day, which is
/// 231,000 trips in each of two runs.
#[derive(Clone, Debug, Default)]
struct Names {
    text: Vec<Arc<str>>,
    number: BTreeMap<Arc<str>, u32>,
}

impl Names {
    fn number(&mut self, text: &str) -> Result<u32, String> {
        if let Some(&known) = self.number.get(text) {
            return Ok(known);
        }
        let number = index(self.text.len())?;
        let text: Arc<str> = text.into();
        self.text.push(Arc::clone(&text));
        self.number.insert(text, number);
        Ok(number)
    }

    fn text(&self, number: u32) -> &str {
        &self.text[number as usize]
    }
}

fn index(position: usize) -> Result<u32, String> {
    u32::try_from(position).map_err(|_| "Too many trips for one run".into())
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Status {
    Scheduled,
    Waiting,
    Admitted(u32),
    Rejected(&'static str),
}

/// One read-only observation. A zero delay is distinct from an unset delay.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Outcome {
    pub id: TripKey,
    pub observed_at: u32,
    pub status: Status,
    pub vehicle_id: Option<VehicleId>,
    pub traveler_ids: Vec<TravelerId>,
    pub departure_delay: Option<u32>,
}

impl Outcome {
    pub fn to_value(&self) -> Value {
        let (status, reason, actual) = match self.status {
            Status::Scheduled => ("scheduled", None, None),
            Status::Waiting => ("waiting", None, None),
            Status::Admitted(at) => ("admitted", None, Some(at)),
            Status::Rejected(why) => ("rejected", Some(why), None),
        };
        json!({"version":1,"source":self.id.source,"key":self.id.key,
            "observed_at":self.observed_at, "status":status,"reason":reason,
            "vehicle_id":self.vehicle_id,"traveler_ids":self.traveler_ids,
            "actual_departure_time":actual,"departure_delay":self.departure_delay})
    }
}

/// The travelers on a trip, in the order given. Read them with [`People::ids`].
///
/// Memory (#0145): most trips carry nobody or one person, who then needs no
/// separate list. This saves about 13 MiB on the Bay Bridge day.
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
enum People {
    Nobody,
    One(TravelerId),
    Several(Box<[TravelerId]>),
}

impl People {
    fn new(ids: &[TravelerId]) -> Self {
        match ids {
            [] => Self::Nobody,
            [id] => Self::One(*id),
            ids => Self::Several(ids.into()),
        }
    }

    fn ids(&self) -> &[TravelerId] {
        match self {
            Self::Nobody => &[],
            Self::One(id) => std::slice::from_ref(id),
            Self::Several(ids) => ids,
        }
    }
}

/// A [`VehicleTrip`] with its repeated text replaced by a number from [`Names`].
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
struct Plan {
    /// The node's ID, or the name as given if the network has no such node.
    origin: Endpoint,
    destination: Endpoint,
    vehicle_type: u32,
    desired_departure_time: u32,
    vehicle_id: Option<VehicleId>,
    travelers: People,
}

#[derive(Clone, Debug)]
struct Record {
    source: u32,
    key: Arc<str>,
    /// The first version delivered. A conflict has no canonical plan, so use
    /// [`AdmissionBatch::plan`] wherever a trip may be in conflict.
    plan: Plan,
    /// The movement this was submitted before.
    submitted: u32,
    status: Status,
    /// Created when the trip comes due, unless the trip names a vehicle.
    created: Option<VehicleId>,
    /// Where the run will move it. The batch only keeps it.
    way: Way,
    /// Order in which vehicles were created or reserved, from zero.
    number: u32,
}

impl Record {
    fn vehicle(&self) -> Option<VehicleId> {
        self.plan.vehicle_id.or(self.created)
    }
}

/// A fixed order for the versions of a conflict, whichever arrived first. The
/// order of [`Plan`] will not do, because its numbers follow delivery. A new
/// field fails to compile here until it is added.
fn version_order(trip: &VehicleTrip) -> impl Ord + use<> {
    let VehicleTrip {
        origin,
        destination,
        vehicle_type,
        desired_departure_time,
        vehicle_id,
        traveler_ids,
    } = trip.clone();
    (
        desired_departure_time,
        origin,
        destination,
        vehicle_type,
        vehicle_id,
        traveler_ids,
    )
}

/// A piece of road and a route through it.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) struct Way {
    pub piece: u32,
    pub route: u32,
    /// First lane of the route.
    pub start: u32,
    pub entry_gate: Option<u16>,
}

/// A place in the queue at an origin, with what decides whether it can enter.
#[derive(Clone, Debug)]
pub(crate) struct Waiting {
    pub at: u32,
    pub trip: u32,
    pub truck: bool,
    pub way: Way,
}

/// A trip that has been claimed, as the run needs it to enter the road.
pub(crate) struct Ready {
    pub id: TripKey,
    pub truck: bool,
    pub vehicle: VehicleId,
    pub number: u32,
    pub way: Way,
}

/// The trips of a run and who uses them. Only the engine changes this state. A
/// source key identifies a single trip for the lifetime of this value.
///
/// Inside, a trip goes by its position in `records`: the third new key is
/// 2 everywhere, for good. `index` finds the position of a key, and `key` goes
/// back. Delivery order has no meaning, so a position MUST NOT decide which trip
/// goes first. Sort by `key`.
///
/// Memory (#0145): a position is 4 bytes and a key is text. Holding keys in the
/// list of due trips alone would add about 70 MiB on the Bay Bridge day.
#[derive(Clone, Debug)]
pub struct AdmissionBatch {
    /// The registry is kept apart, in a form that copies cheaply.
    scenario: Scenario,
    registry: Registry,
    names: Names,
    records: Vec<Record>,
    /// Positions by source, then key.
    index: BTreeMap<Arc<str>, BTreeMap<Arc<str>, u32>>,
    /// Every version of each trip in conflict.
    conflicts: BTreeMap<u32, BTreeSet<Plan>>,
    /// Scheduled trips by desired departure time.
    due: BTreeMap<u32, Vec<u32>>,
    /// Trips waiting at each origin.
    queues: BTreeMap<NodeId, VecDeque<Waiting>>,
    /// Each vehicle and traveler in use, with the trip that holds it.
    vehicles: BTreeMap<VehicleId, u32>,
    travelers: BTreeMap<TravelerId, u32>,
    claimed: u32,
    next: Option<u32>,
}

impl AdmissionBatch {
    /// Seal a batch atomically. Malformed records fail the whole submission.
    /// Conflicting keys reject every competing version independent of order.
    pub fn new(
        scenario: Scenario,
        proposals: impl IntoIterator<Item = TripProposal>,
    ) -> Result<Self, String> {
        let mut batch = Self::open(scenario)?;
        batch.submit(proposals, |_, _| Some(Way::default()))?;
        Ok(batch)
    }

    /// An empty batch, open for submissions between movements.
    pub(crate) fn open(mut scenario: Scenario) -> Result<Self, String> {
        scenario.validate()?;
        let mut names = Names::default();
        let vehicles = std::mem::take(&mut scenario.vehicles).into_iter();
        let registry = Registry {
            vehicles: vehicles
                .map(|(id, kind)| Ok((id, names.number(&kind)?)))
                .collect::<Result<BTreeMap<_, _>, String>>()?
                .into(),
            travelers: std::mem::take(&mut scenario.travelers).into(),
        };
        Ok(Self {
            scenario,
            registry,
            names,
            records: Vec::new(),
            index: BTreeMap::new(),
            conflicts: BTreeMap::new(),
            due: BTreeMap::new(),
            queues: BTreeMap::new(),
            vehicles: BTreeMap::new(),
            travelers: BTreeMap::new(),
            claimed: 0,
            next: Some(0),
        })
    }

    fn record(&self, position: u32) -> &Record {
        &self.records[position as usize]
    }

    /// The plan of a trip that is not in conflict.
    fn plan(&self, position: u32) -> Option<&Plan> {
        (!self.conflicts.contains_key(&position)).then(|| &self.record(position).plan)
    }

    /// Whether a movement has passed since the trip was submitted. Until then
    /// its key can still conflict, and no outcome reports it.
    fn settled(&self, position: u32) -> bool {
        self.next != Some(self.record(position).submitted)
    }

    fn position(&self, id: &TripKey) -> Option<u32> {
        let keys = self.index.get(id.source.as_str())?;
        keys.get(id.key.as_str()).copied()
    }

    /// Every trip, by source and key.
    fn positions(&self) -> impl Iterator<Item = u32> + '_ {
        self.index.values().flat_map(|keys| keys.values().copied())
    }

    /// Source and key, which order trips that share a departure time.
    fn key(&self, position: u32) -> (&str, &str) {
        let record = self.record(position);
        (self.names.text(record.source), &record.key)
    }

    fn id(&self, position: u32) -> TripKey {
        let (source, key) = self.key(position);
        TripKey {
            source: source.into(),
            key: key.into(),
        }
    }

    fn look_up(&self, end: &mut Endpoint) {
        if let Endpoint::Name(name) = end
            && let Some(&node) = self.scenario.names.get(name)
        {
            *end = node.into();
        }
    }

    fn compact(&mut self, trip: &VehicleTrip) -> Result<Plan, String> {
        Ok(Plan {
            origin: trip.origin.clone(),
            destination: trip.destination.clone(),
            vehicle_type: self.names.number(&trip.vehicle_type)?,
            desired_departure_time: trip.desired_departure_time,
            vehicle_id: trip.vehicle_id,
            travelers: People::new(&trip.traveler_ids),
        })
    }

    fn expand(&self, plan: &Plan) -> VehicleTrip {
        VehicleTrip {
            origin: plan.origin.clone(),
            destination: plan.destination.clone(),
            vehicle_type: self.names.text(plan.vehicle_type).into(),
            desired_departure_time: plan.desired_departure_time,
            vehicle_id: plan.vehicle_id,
            traveler_ids: plan.travelers.ids().into(),
        }
    }

    fn matches(&self, plan: &Plan, trip: &VehicleTrip) -> bool {
        plan.desired_departure_time == trip.desired_departure_time
            && plan.vehicle_id == trip.vehicle_id
            && plan.travelers.ids() == trip.traveler_ids
            && plan.origin == trip.origin
            && plan.destination == trip.destination
            && self.names.text(plan.vehicle_type) == trip.vehicle_type
    }

    /// The trip, or every version of a conflict in a fixed order.
    fn versions(&self, position: u32) -> Vec<VehicleTrip> {
        match self.conflicts.get(&position) {
            None => vec![self.expand(&self.record(position).plan)],
            Some(plans) => {
                let mut trips: Vec<_> = plans.iter().map(|plan| self.expand(plan)).collect();
                trips.sort_by_cached_key(version_order);
                trips
            }
        }
    }

    fn rejection(&self, id: &TripKey, trip: &VehicleTrip) -> Option<&'static str> {
        let known = &self.scenario;
        if !known.sources.contains(&id.source) {
            return Some("invalid_source");
        }
        let missing = |end: &Endpoint, nodes: &BTreeSet<NodeId>| {
            end.node().is_none_or(|node| !nodes.contains(&node))
        };
        if missing(&trip.origin, &known.origins) {
            return Some("invalid_origin");
        }
        if missing(&trip.destination, &known.destinations) {
            return Some("invalid_destination");
        }
        if !known.vehicle_types.contains(&trip.vehicle_type) {
            return Some("invalid_vehicle_type");
        }
        if trip.vehicle_id.is_some_and(|id| {
            let kind = self.registry.vehicles.get(&id).copied();
            kind.is_none_or(|kind| self.names.text(kind) != trip.vehicle_type)
        }) {
            return Some("invalid_vehicle");
        }
        let mut seen = BTreeSet::new();
        if trip
            .traveler_ids
            .iter()
            .any(|&id| !self.registry.travelers.contains(&id) || !seen.insert(id))
        {
            return Some("invalid_traveler");
        }
        None
    }

    /// Add proposals that take effect at the next movement. However they are
    /// divided or ordered between two movements, the same proposals leave the
    /// same state. An error changes nothing. A known destination still has to
    /// be reachable from the requested entry, which `find_way` decides.
    pub(crate) fn submit(
        &mut self,
        proposals: impl IntoIterator<Item = TripProposal>,
        mut find_way: impl FnMut(&TripKey, &VehicleTrip) -> Option<Way>,
    ) -> Result<(), String> {
        let mut proposals: Vec<_> = proposals.into_iter().collect();
        for proposal in &mut proposals {
            proposal.validate()?;
            // From here on, a node's name and its ID are the same place.
            let VehicleTrip {
                origin,
                destination,
                ..
            } = &mut proposal.trip;
            self.look_up(origin);
            self.look_up(destination);
            self.check_time_and_version(proposal)?;
        }
        // A proposal adds at most one record and two names, even when it only
        // adds a version to a conflict. Check that both numberings have room
        // before changing anything.
        let used = self.records.len().max(self.names.text.len());
        index(used.saturating_add(proposals.len().saturating_mul(2)))?;
        for TripProposal { id, trip } in proposals {
            // Only a settled key can outlive the clock, and it changes nothing.
            let Some(next) = self.next else { continue };
            if let Some(position) = self.position(&id) {
                // Retries change nothing. The check above leaves nothing else
                // for a settled key, except a settled conflict.
                let retry = |plan| self.matches(plan, &trip);
                if !self.settled(position) && !self.plan(position).is_some_and(retry) {
                    self.conflict(position, &trip)?;
                }
                continue;
            }
            let mut way = Way::default();
            let status = match self.rejection(&id, &trip) {
                Some(reason) => Status::Rejected(reason),
                None => match find_way(&id, &trip) {
                    Some(found) => {
                        way = found;
                        Status::Scheduled
                    }
                    None => Status::Rejected("invalid_destination"),
                },
            };
            let position = index(self.records.len())?;
            if status == Status::Scheduled {
                let due = self.due.entry(trip.desired_departure_time);
                due.or_default().push(position);
            }
            let plan = self.compact(&trip)?;
            let source = self.names.number(&id.source)?;
            let key: Arc<str> = id.key.into();
            let shared = Arc::clone(&self.names.text[source as usize]);
            let keys = self.index.entry(shared).or_default();
            keys.insert(Arc::clone(&key), position);
            self.records.push(Record {
                source,
                key,
                plan,
                submitted: next,
                status,
                created: None,
                way,
                number: 0,
            });
        }
        Ok(())
    }

    /// Reject a key whose versions differ, and keep them all for the record.
    fn conflict(&mut self, position: u32, trip: &VehicleTrip) -> Result<(), String> {
        let plan = self.compact(trip)?;
        if let Some(first) = self.plan(position).cloned() {
            let record = &mut self.records[position as usize];
            record.status = Status::Rejected("conflicting_key");
            let at = first.desired_departure_time;
            if let Some(due) = self.due.get_mut(&at) {
                // Positions are added in ascending order.
                if let Ok(place) = due.binary_search(&position) {
                    due.remove(place);
                }
                if due.is_empty() {
                    self.due.remove(&at);
                }
            }
            self.conflicts.insert(position, [first].into());
        }
        self.conflicts.entry(position).or_default().insert(plan);
        Ok(())
    }

    /// Every trip that changed something, by the movement it was submitted
    /// before and then by key.
    pub(crate) fn submitted(&self) -> BTreeMap<u32, Vec<TripProposal>> {
        let mut out = BTreeMap::<_, Vec<_>>::new();
        for position in self.positions() {
            let trips = self.versions(position).into_iter();
            out.entry(self.record(position).submitted)
                .or_default()
                .extend(trips.map(|trip| TripProposal {
                    id: self.id(position),
                    trip,
                }));
        }
        out
    }

    /// A settled key accepts exact retries only, at any time. A conflict has
    /// no canonical version, so any retry of it leaves the rejection standing.
    /// A new trip cannot ask to depart before the next movement.
    fn check_time_and_version(&self, proposal: &TripProposal) -> Result<(), String> {
        let TripProposal { id, trip } = proposal;
        if let Some(position) = self.position(id).filter(|&i| self.settled(i)) {
            return match self.plan(position) {
                Some(plan) if !self.matches(plan, trip) => Err(format!(
                    "Trip {}/{} was already submitted with different details",
                    id.source, id.key
                )),
                _ => Ok(()),
            };
        }
        let next = self.next.ok_or("Trip clock exhausted")?;
        let desired = trip.desired_departure_time;
        if desired < next {
            return Err(format!(
                "Trip {}/{} asks to depart at movement {desired}, before the next movement {next}",
                id.source, id.key
            ));
        }
        Ok(())
    }

    /// The next movement index, or None when the u32 clock is exhausted.
    pub fn next_step(&self) -> Option<u32> {
        self.next
    }

    /// Move the clock past movements in which nothing would happen here.
    pub(crate) fn skip_to(&mut self, step: u32) -> Result<(), String> {
        if self.next.is_none_or(|next| step < next) {
            return Err(format!("Movement {step} is already over"));
        }
        if self.due.first_key_value().is_some_and(|(at, _)| *at < step)
            || self.heads().next().is_some()
        {
            return Err(format!("A trip needs the road before movement {step}"));
        }
        self.next = Some(step);
        Ok(())
    }

    pub(crate) fn seed(&self) -> i64 {
        self.scenario.seed
    }

    /// Creation is independent of entry. Waiting reserves the identity, and
    /// a supplied identity already exists. Iteration follows stable key order.
    pub(crate) fn creations(&self, step: u32) -> Vec<Value> {
        let rate = self.scenario.steps_per_second;
        self.positions()
            .filter(|&i| self.record(i).plan.desired_departure_time == step)
            .filter_map(|i| {
                let vehicle = self.record(i).created?;
                let (source, key) = self.key(i);
                Some(json!({
                    "source":source, "key":key, "id":vehicle, "type":"vehicle",
                    "created_tick":step/rate, "created_substep":step%rate
                }))
            })
            .collect()
    }

    /// Validate the entire blockage input before processing a movement. Process
    /// requests and publish all grants in (desired time, source, key) order.
    pub fn advance(&mut self, blocked: &BTreeSet<NodeId>) -> Result<Vec<TripKey>, String> {
        if !blocked.is_subset(&self.scenario.origins) {
            return Err("Unknown blocked origin".into());
        }
        self.begin()?;
        let open = |w: &&Waiting| {
            let origin = self.record(w.trip).plan.origin.node();
            origin.is_some_and(|node| !blocked.contains(&node))
        };
        let granted = self.heads().filter(open).map(|w| w.trip).collect();
        let granted = self.admit(granted)?;
        Ok(granted.into_iter().map(|i| self.id(i)).collect())
    }

    /// A trip that has come due and was not rejected.
    pub(crate) fn ready(&self, position: u32) -> Option<Ready> {
        let record = self.record(position);
        Some(Ready {
            id: self.id(position),
            truck: self.names.text(record.plan.vehicle_type) == "truck",
            vehicle: record.vehicle()?,
            number: record.number,
            way: record.way,
        })
    }

    /// The first trip waiting at each origin.
    pub(crate) fn heads(&self) -> impl Iterator<Item = &Waiting> {
        self.queues.values().filter_map(VecDeque::front)
    }

    /// Whether one waiting trip goes before another: earlier desired
    /// departure, then source and key.
    pub(crate) fn before(&self, a: &Waiting, b: &Waiting) -> bool {
        (a.at, self.key(a.trip)) < (b.at, self.key(b.trip))
    }

    /// A conflict has no unique planned trip. Its outcome still names its key.
    pub fn trip(&self, id: &TripKey) -> Option<VehicleTrip> {
        self.plan(self.position(id)?).map(|plan| self.expand(plan))
    }

    pub(crate) fn has_entered(&self, id: &TripKey) -> bool {
        self.position(id)
            .is_some_and(|i| matches!(self.record(i).status, Status::Admitted(_)))
    }

    /// Nothing is unreported, scheduled or waiting.
    pub(crate) fn exhausted(&self) -> bool {
        // Records keep the order of submission.
        let newest = self.records.last();
        newest.is_none_or(|trip| self.next != Some(trip.submitted))
            && self.due.is_empty()
            && self.queues.values().all(VecDeque::is_empty)
    }

    /// Open the next movement. Trips that come due claim their vehicle and
    /// travelers and start waiting, in (desired time, source, key) order.
    pub(crate) fn begin(&mut self) -> Result<u32, String> {
        let now = self.next.ok_or("Trip clock exhausted")?;
        while let Some(entry) = self.due.first_entry().filter(|due| *due.key() <= now) {
            let mut trips = entry.remove();
            trips.sort_unstable_by(|&a, &b| self.key(a).cmp(&self.key(b)));
            for position in trips {
                self.claim(position)?;
            }
        }
        Ok(now)
    }

    fn claim(&mut self, position: u32) -> Result<(), String> {
        // Name the fields, so that claims can change while the plan is read.
        let record = &self.records[position as usize];
        let created = if record.plan.vehicle_id.is_none() {
            let (source, key) = self.key(position);
            let key = json!(["vehicle-trip-v1", source, key]);
            let Scenario { world, seed, .. } = &self.scenario;
            Some(VehicleId::create(*seed, world, &key)?)
        } else {
            None
        };
        let vehicle = record.plan.vehicle_id.or(created);
        let vehicle = vehicle.ok_or("Missing vehicle identity")?;
        let origin = record.plan.origin.node().ok_or("Missing origin")?;
        let people = record.plan.travelers.ids();
        // Check the whole group before reserving anyone, including when the
        // requested entry cannot open until a later movement.
        if (created.is_some() && self.registry.vehicles.contains_key(&vehicle))
            || self.vehicles.contains_key(&vehicle)
            || people.iter().any(|p| self.travelers.contains_key(p))
        {
            self.records[position as usize].status = Status::Rejected("identity_conflict");
            return Ok(());
        }
        self.vehicles.insert(vehicle, position);
        self.travelers.extend(people.iter().map(|&p| (p, position)));
        let waiting = Waiting {
            at: record.plan.desired_departure_time,
            trip: position,
            truck: self.names.text(record.plan.vehicle_type) == "truck",
            way: record.way,
        };
        self.queues.entry(origin).or_default().push_back(waiting);
        let record = &mut self.records[position as usize];
        record.created = created;
        record.status = Status::Waiting;
        // One number per trip, so there are never more than positions.
        record.number = self.claimed;
        self.claimed += 1;
        Ok(())
    }

    /// Let these waiting trips enter and close the movement. Each must be the
    /// first at its origin. Grants follow (desired time, source, key) order.
    pub(crate) fn admit(&mut self, mut granted: Vec<u32>) -> Result<Vec<u32>, String> {
        let now = self.next.ok_or("Trip clock exhausted")?;
        granted.sort_unstable_by(|&a, &b| {
            let order = |i| (self.record(i).plan.desired_departure_time, self.key(i));
            order(a).cmp(&order(b))
        });
        for &position in &granted {
            let record = &mut self.records[position as usize];
            let origin = record.plan.origin.node();
            let queue = origin.and_then(|node| self.queues.get_mut(&node));
            let first = queue.and_then(VecDeque::pop_front);
            if first.is_none_or(|first| first.trip != position) {
                return Err("Granted a trip out of turn".into());
            }
            record.status = Status::Admitted(now);
        }
        self.next = now.checked_add(1);
        Ok(granted)
    }

    /// An arrival ends the vehicle's trip. Free the vehicle and its travelers
    /// for trips that come due at a later movement.
    pub(crate) fn release(&mut self, vehicle: VehicleId) -> Result<(), String> {
        let position = self.vehicles.remove(&vehicle);
        let position = position.ok_or("Missing vehicle claim")?;
        for person in self.records[position as usize].plan.travelers.ids() {
            self.travelers.remove(person);
        }
        Ok(())
    }

    /// Read the latest committed movement. A trip first appears once the
    /// movement after its submission has committed.
    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        let at = self.next.map_or(Some(u32::MAX), |step| step.checked_sub(1));
        self.positions().filter_map(move |i| {
            let observed_at = at.filter(|_| self.settled(i))?;
            let record = self.record(i);
            let served = !matches!(record.status, Status::Rejected(_));
            let people = record.plan.travelers.ids();
            Some(Outcome {
                id: self.id(i),
                observed_at,
                status: record.status.clone(),
                vehicle_id: record.vehicle().filter(|_| served),
                traveler_ids: if served { people.into() } else { vec![] },
                departure_delay: match record.status {
                    Status::Admitted(actual) => Some(actual - record.plan.desired_departure_time),
                    _ => None,
                },
            })
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CAR: &str = "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e";
    const ANA: &str = "citizen_a4655e1a-5215-4393-bbb8-d7d336f72478";

    fn node(name: &str) -> NodeId {
        NodeId::named("w", name)
    }

    fn scenario() -> Result<Scenario, String> {
        let set = |names: &[&str]| names.iter().map(|&s| s.into()).collect();
        Ok(Scenario {
            world: "w".into(),
            seed: 42,
            steps_per_second: 12,
            sources: set(&["a"]),
            names: ["oak", "campus"].map(|n| (n.into(), node(n))).into(),
            origins: [node("oak")].into(),
            destinations: [node("campus")].into(),
            vehicle_types: set(&["car", "truck"]),
            vehicles: [(CAR.parse()?, "car".into())].into(),
            travelers: [ANA.parse()?].into(),
        })
    }

    fn trip(source: &str, key: &str, origin: &str, at: u32) -> TripProposal {
        TripProposal {
            id: TripKey {
                source: source.into(),
                key: key.into(),
            },
            trip: VehicleTrip {
                origin: origin.into(),
                destination: "campus".into(),
                vehicle_type: "car".into(),
                desired_departure_time: at,
                vehicle_id: None,
                traveler_ids: vec![],
            },
        }
    }

    fn truck(mut proposal: TripProposal) -> TripProposal {
        proposal.trip.vehicle_type = "truck".into();
        proposal
    }

    #[test]
    fn a_settled_conflict_keeps_the_versions_it_had() -> Result<(), String> {
        let first = trip("a", "x", "oak", 0);
        let mut batch = AdmissionBatch::new(scenario()?, [first.clone(), truck(first)])?;
        batch.advance(&BTreeSet::new())?;
        let before = batch.clone();
        // A third version is a retry of a rejected key, even with new names.
        batch.submit(
            [trip("a", "x", "elsewhere", 9)],
            |_, _| Some(Way::default()),
        )?;
        assert!(batch.outcomes().eq(before.outcomes()));
        assert_eq!(batch.submitted(), before.submitted());
        Ok(())
    }

    #[test]
    fn a_vehicle_registered_under_another_type_is_invalid() -> Result<(), String> {
        let mut wrong = truck(trip("a", "1", "oak", 0));
        wrong.trip.vehicle_id = Some(CAR.parse()?);
        let mut batch = AdmissionBatch::new(scenario()?, [wrong])?;
        batch.advance(&BTreeSet::new())?;
        let status = batch.outcomes().next().map(|o| o.status);
        assert_eq!(status, Some(Status::Rejected("invalid_vehicle")));
        Ok(())
    }

    #[test]
    fn only_registered_vehicles_and_travelers_can_take_a_trip() -> Result<(), String> {
        const VAN: &str = "vehicle_20231002-c045-4884-9712-81933fe47943";
        const STRANGER: &str = "citizen_b60dbac4-d4c8-4a60-9bd4-91881614bb55";
        let mut two = scenario()?;
        two.vehicles.insert(VAN.parse()?, "truck".into());
        let mut van = truck(trip("a", "1", "oak", 0));
        van.trip.vehicle_id = Some(VAN.parse()?);
        let mut stranger = trip("a", "2", "oak", 0);
        stranger.trip.traveler_ids = vec![STRANGER.parse()?];
        let mut batch = AdmissionBatch::new(two, [van, stranger])?;
        batch.advance(&BTreeSet::new())?;
        let status: Vec<_> = batch.outcomes().map(|o| o.status).collect();
        let expected = [Status::Admitted(0), Status::Rejected("invalid_traveler")];
        assert_eq!(status, expected);
        Ok(())
    }

    #[test]
    fn a_created_vehicle_never_takes_a_registered_id() -> Result<(), String> {
        let request = trip("a", "1", "oak", 0);
        let mut batch = AdmissionBatch::new(scenario()?, [request.clone()])?;
        batch.advance(&BTreeSet::new())?;
        let created = batch.outcomes().next().and_then(|o| o.vehicle_id);
        let mut taken = scenario()?;
        taken
            .vehicles
            .insert(created.ok_or("No vehicle")?, "car".into());
        let mut batch = AdmissionBatch::new(taken, [request])?;
        batch.advance(&BTreeSet::new())?;
        let status = batch.outcomes().next().map(|o| o.status);
        assert_eq!(status, Some(Status::Rejected("identity_conflict")));
        Ok(())
    }

    #[test]
    fn emptying_a_departure_time_leaves_nothing_due() -> Result<(), String> {
        let first = trip("a", "x", "oak", 3);
        let mut batch = AdmissionBatch::new(scenario()?, [first.clone(), truck(first)])?;
        batch.skip_to(5)?;
        assert!(batch.exhausted());
        Ok(())
    }

    #[test]
    fn departure_time_then_key_decides_who_goes_first() -> Result<(), String> {
        let trips = [
            trip("a", "b", "oak", 1),
            trip("a", "a", "oak", 1),
            trip("a", "z", "oak", 0),
        ];
        let mut batch = AdmissionBatch::new(scenario()?, trips)?;
        batch.advance(&[node("oak")].into())?;
        batch.begin()?;
        let queue: Vec<_> = batch.queues.values().flatten().cloned().collect();
        assert_eq!(queue.iter().map(|w| w.trip).collect::<Vec<_>>(), [2, 1, 0]);
        assert!(batch.before(&queue[0], &queue[1]));
        assert!(batch.before(&queue[1], &queue[2]));
        assert!(!batch.before(&queue[2], &queue[0]));
        assert_eq!(batch.admit(vec![1, 2])?, [2, 1]);
        Ok(())
    }

    #[test]
    fn a_settled_key_refuses_a_change_to_any_detail() -> Result<(), String> {
        let first = trip("a", "1", "oak", 3);
        let mut batch = AdmissionBatch::new(scenario()?, [first.clone()])?;
        // Staying at the same movement settles nothing.
        batch.skip_to(0)?;
        assert_eq!(batch.outcomes().count(), 0);
        batch.skip_to(1)?;
        assert_eq!(batch.outcomes().count(), 1);
        let mut changed = vec![first.clone(); 6];
        changed[0].trip.origin = "elm".into();
        changed[1].trip.destination = "clinic".into();
        changed[2].trip.vehicle_type = "truck".into();
        changed[3].trip.desired_departure_time = 4;
        changed[4].trip.vehicle_id = Some(CAR.parse()?);
        changed[5].trip.traveler_ids = vec![ANA.parse()?];
        let way = |_: &TripKey, _: &VehicleTrip| Some(Way::default());
        for other in changed {
            assert!(batch.submit([other.clone()], way).is_err(), "{other:?}");
        }
        batch.submit([first], way)
    }

    #[test]
    fn a_trip_cannot_name_a_traveler_twice() -> Result<(), String> {
        let mut twice = trip("a", "1", "oak", 0);
        twice.trip.traveler_ids = vec![ANA.parse()?; 2];
        let mut batch = AdmissionBatch::new(scenario()?, [twice])?;
        batch.advance(&BTreeSet::new())?;
        let status = batch.outcomes().next().map(|o| o.status);
        assert_eq!(status, Some(Status::Rejected("invalid_traveler")));
        Ok(())
    }
}
