//! Engine side of the VehicleTrip contract. See docs/vehicle-trip.md.
//! An [`AdmissionBatch`] on its own is the closed batch. A run keeps one open.
//! The example entry rule grants one vehicle per open origin per movement.
//! Logical identity is claimed at the desired time, even when entry must wait.
use crate::{TripKey, TripProposal, VehicleTrip, identity::entity_id};
use citiesspire_traffic_trip::{is_token, is_traveler_id, is_vehicle_id};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, VecDeque, btree_map::Entry};

/// The scenario supplies these references once. The producer cannot register
/// a new location, traveler or existing vehicle by submitting a trip.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Scenario {
    pub world: String,
    pub seed: i64,
    pub steps_per_second: u32,
    pub sources: BTreeSet<String>,
    pub origins: BTreeSet<String>,
    pub destinations: BTreeSet<String>,
    pub vehicle_types: BTreeSet<String>,
    pub vehicles: BTreeMap<String, String>,
    pub travelers: BTreeSet<String>,
}

impl Scenario {
    fn validate(&self) -> Result<(), String> {
        if self.seed.unsigned_abs() >= 1_u64 << 53
            || self.steps_per_second == 0
            || !is_token(&self.world)
            || [
                &self.sources,
                &self.origins,
                &self.destinations,
                &self.vehicle_types,
            ]
            .into_iter()
            .flatten()
            .any(|s| !is_token(s))
            || self
                .vehicles
                .iter()
                .any(|(id, kind)| !is_vehicle_id(id) || !self.vehicle_types.contains(kind))
            || self.travelers.iter().any(|id| !is_traveler_id(id))
        {
            return Err("Invalid trip scenario clock, seed or registry".into());
        }
        Ok(())
    }

    fn rejection(&self, id: &TripKey, trip: &VehicleTrip) -> Option<&'static str> {
        if !self.sources.contains(&id.source) {
            return Some("invalid_source");
        }
        if !self.origins.contains(&trip.origin) {
            return Some("invalid_origin");
        }
        if !self.destinations.contains(&trip.destination) {
            return Some("invalid_destination");
        }
        if !self.vehicle_types.contains(&trip.vehicle_type) {
            return Some("invalid_vehicle_type");
        }
        if trip
            .vehicle_id
            .as_ref()
            .is_some_and(|v| self.vehicles.get(v) != Some(&trip.vehicle_type))
        {
            return Some("invalid_vehicle");
        }
        let mut seen = BTreeSet::new();
        if trip
            .traveler_ids
            .iter()
            .any(|v| !self.travelers.contains(v) || !seen.insert(v))
        {
            return Some("invalid_traveler");
        }
        None
    }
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
    pub vehicle_id: Option<String>,
    pub traveler_ids: Vec<String>,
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

#[derive(Clone, Debug, Eq, PartialEq)]
struct Record {
    /// None for a conflict, which has no canonical journey.
    trip: Option<VehicleTrip>,
    /// Every version of a conflict, in a fixed order, so the state does not
    /// depend on which arrived first.
    versions: Vec<VehicleTrip>,
    /// The movement this was submitted before.
    submitted: u32,
    status: Status,
    /// Assigned when the trip comes due, unless the trip names a vehicle.
    assigned: Option<String>,
    /// Where the run will move it. The batch only keeps it.
    way: Way,
    /// Order in which vehicles were created or reserved, from zero.
    number: u32,
}

impl Record {
    fn vehicle(&self) -> Option<&str> {
        let named = self.trip.as_ref().and_then(|t| t.vehicle_id.as_deref());
        named.or(self.assigned.as_deref())
    }
}

/// Any fixed order will do for the versions of a conflict, if it covers every
/// field. A new field fails to compile here until it is added.
fn order(a: &VehicleTrip, b: &VehicleTrip) -> std::cmp::Ordering {
    fn key(trip: &VehicleTrip) -> impl Ord + '_ {
        let VehicleTrip {
            origin,
            destination,
            vehicle_type,
            desired_departure_time,
            vehicle_id,
            traveler_ids,
        } = trip;
        (
            desired_departure_time,
            origin,
            destination,
            vehicle_type,
            vehicle_id,
            traveler_ids,
        )
    }
    key(a).cmp(&key(b))
}

/// A piece of road and a route through it.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(crate) struct Way {
    pub piece: usize,
    pub route: usize,
    /// First lane of the route.
    pub start: usize,
    pub entry_gate: Option<usize>,
}

/// A place in the queue at an origin, with what decides whether it can enter.
/// Ordered by desired departure, then key.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct Waiting {
    pub at: u32,
    pub id: TripKey,
    pub truck: bool,
    pub way: Way,
}

/// A trip that has been claimed, as the run needs it to enter the road.
pub(crate) struct Ready<'a> {
    pub trip: &'a VehicleTrip,
    pub vehicle: &'a str,
    pub number: u32,
    pub way: Way,
}

/// Each entry references its immutable request. Only the engine owns mutable state.
/// A source key identifies a single trip for the lifetime of this value.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AdmissionBatch {
    scenario: Scenario,
    records: BTreeMap<TripKey, Record>,
    /// Keys first submitted since the last movement. They can still conflict,
    /// and no outcome reports them yet. Every other key is settled.
    fresh: BTreeSet<TripKey>,
    /// Scheduled trips by desired departure time, then key.
    due: BTreeSet<(u32, TripKey)>,
    queues: BTreeMap<String, VecDeque<Waiting>>,
    /// Each claimed vehicle and traveler, with the trip that holds it.
    claims: BTreeMap<String, TripKey>,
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
    pub(crate) fn open(scenario: Scenario) -> Result<Self, String> {
        scenario.validate()?;
        Ok(Self {
            scenario,
            records: BTreeMap::new(),
            fresh: BTreeSet::new(),
            due: BTreeSet::new(),
            claims: BTreeMap::new(),
            claimed: 0,
            queues: BTreeMap::new(),
            next: Some(0),
        })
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
        let proposals: Vec<_> = proposals.into_iter().collect();
        for proposal in &proposals {
            proposal.validate()?;
            self.check_time_and_version(proposal)?;
        }
        for TripProposal { id, trip } in proposals {
            // Only a settled key can outlive the clock, and it changes nothing.
            let Some(next) = self.next else { continue };
            match self.records.entry(id) {
                Entry::Occupied(mut e) => {
                    let record = e.get();
                    // Retries change nothing. The check above leaves nothing
                    // else for a settled key, except a settled conflict.
                    if !self.fresh.contains(e.key()) || record.trip.as_ref() == Some(&trip) {
                        continue;
                    }
                    if let Some(prior) = e.get_mut().trip.take() {
                        self.due
                            .remove(&(prior.desired_departure_time, e.key().clone()));
                        let record = e.get_mut();
                        record.versions.push(prior);
                        record.status = Status::Rejected("conflicting_key");
                        record.way = Way::default();
                    }
                    let versions = &mut e.get_mut().versions;
                    if let Err(place) = versions.binary_search_by(|v| order(v, &trip)) {
                        versions.insert(place, trip);
                    }
                }
                Entry::Vacant(e) => {
                    let id = e.key();
                    let mut way = Way::default();
                    let status = match self.scenario.rejection(id, &trip) {
                        Some(reason) => Status::Rejected(reason),
                        None => match find_way(id, &trip) {
                            Some(found) => {
                                way = found;
                                Status::Scheduled
                            }
                            None => Status::Rejected("invalid_destination"),
                        },
                    };
                    if status == Status::Scheduled {
                        self.due.insert((trip.desired_departure_time, id.clone()));
                    }
                    self.fresh.insert(id.clone());
                    e.insert(Record {
                        trip: Some(trip),
                        versions: Vec::new(),
                        submitted: next,
                        status,
                        assigned: None,
                        way,
                        number: 0,
                    });
                }
            }
        }
        Ok(())
    }

    /// Every trip that changed something, by the movement it was submitted
    /// before and then by key.
    pub(crate) fn submitted(&self) -> BTreeMap<u32, Vec<TripProposal>> {
        let mut out = BTreeMap::<_, Vec<_>>::new();
        for (id, record) in &self.records {
            let trips = record.trip.iter().chain(&record.versions);
            out.entry(record.submitted)
                .or_default()
                .extend(trips.map(|trip| TripProposal {
                    id: id.clone(),
                    trip: trip.clone(),
                }));
        }
        out
    }

    /// The record of a key submitted before an earlier movement, if any.
    fn settled(&self, id: &TripKey) -> Option<&Record> {
        self.records.get(id).filter(|_| !self.fresh.contains(id))
    }

    /// A settled key accepts exact retries only, at any time. A conflict has
    /// no canonical version, so any retry of it leaves the rejection standing.
    /// A new trip cannot ask to depart before the next movement.
    fn check_time_and_version(&self, proposal: &TripProposal) -> Result<(), String> {
        let TripProposal { id, trip } = proposal;
        if let Some(record) = self.settled(id) {
            return match &record.trip {
                Some(prior) if prior != trip => Err(format!(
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
        if self.due.first().is_some_and(|(at, _)| *at < step) || self.heads().next().is_some() {
            return Err(format!("A trip needs the road before movement {step}"));
        }
        // The first skipped movement would have reported new submissions.
        if self.next != Some(step) {
            self.fresh.clear();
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
        self.records
            .iter()
            .filter_map(|(id, record)| {
                let trip = record.trip.as_ref()?;
                if trip.desired_departure_time != step
                    || trip.vehicle_id.is_some()
                    || matches!(record.status, Status::Rejected(_))
                {
                    return None;
                }
                let vehicle = record.vehicle()?;
                Some(json!({
                    "source":id.source, "key":id.key, "id":vehicle, "type":"vehicle",
                    "created_tick":step/rate, "created_substep":step%rate
                }))
            })
            .collect()
    }

    /// Validate the entire blockage input before processing a movement. Process
    /// requests and publish all grants in (desired time, source, key) order.
    pub fn advance(&mut self, blocked: &BTreeSet<String>) -> Result<Vec<TripKey>, String> {
        if !blocked.is_subset(&self.scenario.origins) {
            return Err("Unknown blocked origin".into());
        }
        self.begin()?;
        let granted: Vec<_> = self
            .heads()
            .filter(|waiting| {
                self.trip(&waiting.id)
                    .is_some_and(|trip| !blocked.contains(&trip.origin))
            })
            .map(|waiting| (waiting.at, waiting.id.clone()))
            .collect();
        self.admit(granted)
    }

    /// A trip that has come due and was not rejected.
    pub(crate) fn ready(&self, id: &TripKey) -> Option<Ready<'_>> {
        let record = self.records.get(id)?;
        Some(Ready {
            trip: record.trip.as_ref()?,
            vehicle: record.vehicle()?,
            number: record.number,
            way: record.way,
        })
    }

    /// The first trip waiting at each origin.
    pub(crate) fn heads(&self) -> impl Iterator<Item = &Waiting> {
        self.queues.values().filter_map(VecDeque::front)
    }

    /// A conflict has no unique planned trip. Its outcome still names its key.
    pub fn trip(&self, id: &TripKey) -> Option<&VehicleTrip> {
        self.records.get(id)?.trip.as_ref()
    }

    pub(crate) fn has_entered(&self, id: &TripKey) -> bool {
        let record = self.records.get(id);
        record.is_some_and(|record| matches!(record.status, Status::Admitted(_)))
    }

    /// Nothing is unreported, scheduled or waiting.
    pub(crate) fn exhausted(&self) -> bool {
        self.fresh.is_empty() && self.due.is_empty() && self.queues.values().all(VecDeque::is_empty)
    }

    /// Open the next movement. Trips that come due claim their vehicle and
    /// travelers and start waiting, in (desired time, source, key) order.
    pub(crate) fn begin(&mut self) -> Result<u32, String> {
        let now = self.next.ok_or("Trip clock exhausted")?;
        self.fresh.clear();
        while let Some((at, id)) = self.due.first() {
            if *at > now {
                break;
            }
            let record = self.records.get_mut(id).ok_or("Missing scheduled trip")?;
            let trip = record.trip.as_ref().ok_or("Missing scheduled trip data")?;
            let people = &trip.traveler_ids;
            let vehicle = match &trip.vehicle_id {
                Some(id) => id.clone(),
                None => entity_id(
                    self.scenario.seed,
                    &self.scenario.world,
                    "vehicle",
                    &json!(["vehicle-trip-v1", id.source, id.key]),
                )?,
            };
            // Check the whole group before reserving anyone, including when
            // the requested entry cannot open until a later movement.
            if (trip.vehicle_id.is_none() && self.scenario.vehicles.contains_key(&vehicle))
                || self.claims.contains_key(&vehicle)
                || people.iter().any(|p| self.claims.contains_key(p))
            {
                record.status = Status::Rejected("identity_conflict");
            } else {
                self.claims.insert(vehicle.clone(), id.clone());
                self.claims
                    .extend(people.iter().map(|p| (p.clone(), id.clone())));
                if trip.vehicle_id.is_none() {
                    record.assigned = Some(vehicle);
                }
                record.status = Status::Waiting;
                record.number = self.claimed;
                self.claimed = self
                    .claimed
                    .checked_add(1)
                    .ok_or("Too many vehicles for one run")?;
                self.queues
                    .entry(trip.origin.clone())
                    .or_default()
                    .push_back(Waiting {
                        at: trip.desired_departure_time,
                        id: id.clone(),
                        truck: trip.vehicle_type == "truck",
                        way: record.way,
                    });
            }
            self.due.pop_first();
        }
        Ok(now)
    }

    /// Let these waiting trips enter and close the movement. Each must be the
    /// first at its origin. Grants follow (desired time, source, key) order.
    pub(crate) fn admit(
        &mut self,
        mut granted: Vec<(u32, TripKey)>,
    ) -> Result<Vec<TripKey>, String> {
        let now = self.next.ok_or("Trip clock exhausted")?;
        granted.sort_unstable();
        for (_, id) in &granted {
            let record = self.records.get_mut(id).ok_or("Missing pending trip")?;
            let trip = record.trip.as_ref().ok_or("Missing pending trip data")?;
            let first = self
                .queues
                .get_mut(&trip.origin)
                .and_then(VecDeque::pop_front);
            if first.is_none_or(|first| first.id != *id) {
                return Err("Granted a trip out of turn".into());
            }
            record.status = Status::Admitted(now);
        }
        self.next = now.checked_add(1);
        Ok(granted.into_iter().map(|(_, id)| id).collect())
    }

    /// An arrival ends the vehicle's trip. Free the vehicle and its travelers
    /// for trips that come due at a later movement.
    pub(crate) fn release(&mut self, vehicle: &str) -> Result<(), String> {
        let id = self.claims.remove(vehicle).ok_or("Missing vehicle claim")?;
        let record = self.records.get(&id).ok_or("Missing arrived trip")?;
        for person in record.trip.iter().flat_map(|trip| &trip.traveler_ids) {
            self.claims.remove(person);
        }
        Ok(())
    }

    /// Read the latest committed movement. A trip first appears once the
    /// movement after its submission has committed.
    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        let at = self.next.map_or(Some(u32::MAX), |step| step.checked_sub(1));
        self.records.iter().filter_map(move |(id, record)| {
            let observed_at = at?;
            if self.fresh.contains(id) {
                return None;
            }
            let rejected = matches!(record.status, Status::Rejected(_));
            Some(Outcome {
                id: id.clone(),
                observed_at,
                status: record.status.clone(),
                vehicle_id: if rejected {
                    None
                } else {
                    record.vehicle().map(str::to_owned)
                },
                traveler_ids: if rejected {
                    vec![]
                } else {
                    record.trip.as_ref()?.traveler_ids.clone()
                },
                departure_delay: match record.status {
                    Status::Admitted(actual) => {
                        Some(actual - record.trip.as_ref()?.desired_departure_time)
                    }
                    _ => None,
                },
            })
        })
    }
}
