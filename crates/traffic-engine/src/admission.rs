//! Engine side of the closed-batch VehicleTrip contract. See docs/vehicle-trip.md.
//! The example entry rule grants one vehicle per open origin per movement.
//! Logical identity is claimed at the desired time, even when entry must wait.
use crate::{TripKey, TripProposal, VehicleTrip, identity::entity_id};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, VecDeque, btree_map::Entry};
use traffic_trip::{is_token, is_traveler_id, is_vehicle_id};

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
    // A conflict has no canonical journey. Discard the entire payload so
    // even the hidden state is independent of which variant arrived first.
    trip: Option<VehicleTrip>,
    status: Status,
    vehicle: Option<String>,
}

/// Each entry references its immutable request. Only the engine owns mutable state.
/// A source key identifies a single trip for the lifetime of this batch.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AdmissionBatch {
    scenario: Scenario,
    records: BTreeMap<TripKey, Record>,
    due: VecDeque<TripKey>,
    queues: BTreeMap<String, VecDeque<(u32, TripKey)>>,
    claimed: BTreeSet<String>,
    next: Option<u32>,
}

impl AdmissionBatch {
    /// Seal a batch atomically. Malformed records fail the whole submission.
    /// Conflicting keys reject every competing version independent of order.
    pub fn new(
        scenario: Scenario,
        proposals: impl IntoIterator<Item = TripProposal>,
    ) -> Result<Self, String> {
        scenario.validate()?;
        let mut records = BTreeMap::<TripKey, Record>::new();
        for proposal in proposals {
            proposal.validate()?;
            let TripProposal { id, trip } = proposal;
            match records.entry(id) {
                Entry::Occupied(mut e) => {
                    if e.get().trip.as_ref() != Some(&trip) {
                        e.insert(Record {
                            trip: None,
                            vehicle: None,
                            status: Status::Rejected("conflicting_key"),
                        });
                    }
                }
                Entry::Vacant(e) => {
                    let status = scenario
                        .rejection(e.key(), &trip)
                        .map_or(Status::Scheduled, Status::Rejected);
                    e.insert(Record {
                        vehicle: trip.vehicle_id.clone(),
                        trip: Some(trip),
                        status,
                    });
                }
            }
        }
        let mut due: Vec<_> = records
            .iter()
            .filter(|(_, r)| r.status == Status::Scheduled)
            .filter_map(|(id, r)| Some((r.trip.as_ref()?.desired_departure_time, id.clone())))
            .collect();
        due.sort_unstable();
        Ok(Self {
            scenario,
            records,
            due: due.into_iter().map(|(_, id)| id).collect(),
            claimed: BTreeSet::new(),
            queues: BTreeMap::new(),
            next: Some(0),
        })
    }

    /// The next movement index, or None when the u32 clock is exhausted.
    pub fn next_step(&self) -> Option<u32> {
        self.next
    }

    /// Validate the entire blockage input before processing a movement. Process
    /// requests and publish all grants in (desired time, source, key) order.
    pub fn advance(&mut self, blocked: &BTreeSet<String>) -> Result<Vec<TripKey>, String> {
        let now = self.next.ok_or("Trip clock exhausted")?;
        if !blocked.is_subset(&self.scenario.origins) {
            return Err("Unknown blocked origin".into());
        }
        while let Some(id) = self.due.front() {
            let record = self.records.get_mut(id).ok_or("Missing scheduled trip")?;
            let trip = record.trip.as_ref().ok_or("Missing scheduled trip data")?;
            if trip.desired_departure_time > now {
                break;
            }
            let people = &trip.traveler_ids;
            let vehicle = match &record.vehicle {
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
            if (record.vehicle.is_none() && self.scenario.vehicles.contains_key(&vehicle))
                || self.claimed.contains(&vehicle)
                || people.iter().any(|p| self.claimed.contains(p))
            {
                record.status = Status::Rejected("identity_conflict");
            } else {
                self.claimed.insert(vehicle.clone());
                self.claimed.extend(people.iter().cloned());
                record.vehicle = Some(vehicle);
                record.status = Status::Waiting;
                self.queues
                    .entry(trip.origin.clone())
                    .or_default()
                    .push_back((trip.desired_departure_time, id.clone()));
            }
            self.due.pop_front();
        }
        let mut eligible: Vec<_> = self
            .queues
            .iter_mut()
            .filter(|(origin, _)| !blocked.contains(*origin))
            .filter_map(|(_, queue)| queue.pop_front())
            .collect();
        eligible.sort_unstable();
        let mut granted = Vec::with_capacity(eligible.len());
        for (_, id) in eligible {
            self.records
                .get_mut(&id)
                .ok_or("Missing pending trip")?
                .status = Status::Admitted(now);
            granted.push(id);
        }
        self.next = now.checked_add(1);
        Ok(granted)
    }

    /// Read the latest committed movement. Nothing is emitted before step zero.
    pub fn outcomes(&self) -> impl Iterator<Item = Outcome> + '_ {
        let at = self.next.map_or(Some(u32::MAX), |step| step.checked_sub(1));
        self.records.iter().filter_map(move |(id, record)| {
            let observed_at = at?;
            let rejected = matches!(record.status, Status::Rejected(_));
            Some(Outcome {
                id: id.clone(),
                observed_at,
                status: record.status.clone(),
                vehicle_id: if rejected {
                    None
                } else {
                    record.vehicle.clone()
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
