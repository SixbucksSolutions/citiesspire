//! Synthetic #0051 demand on the bay-workday clock, independent of movement.
//! A source supplies times and vehicle classes. The scenario adds endpoints.
//! Only the ordered commit creates entities. The road still decides entry.
mod source;

use crate::identity::entity_id;
use citiesspire_traffic_trip::{TravelerId, TripKey, TripProposal, VehicleId, VehicleTrip};
use serde_json::{Value, json};
use source::{Proposal as SourceSlot, Source};
use std::{iter::Peekable, sync::mpsc, thread};

const DAY: u32 = 86_400;
const MINUTE: u32 = 60;
pub(crate) const WORLD: &str = "bay-workday";
const CITIZEN: &str = "citizen";
pub(crate) const SOURCE: &str = "bay-workday-v1";
pub(crate) const DIRECTIONS: [&str; 2] = ["west", "east"];
const STEPS: u32 = 12;

/// The scenario owns path selection. The full day rotates paths and the
/// morning peak uses a different fixed path for each nominal lane.
pub(crate) trait Routes {
    fn endpoints(&self, side: usize, slot: u32) -> Result<(&str, &str), String>;
}

/// Recorded creation of a vehicle and its driver at desired departure.
/// This event does not establish admission to the road.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DemandEvent {
    pub second: u32,
    pub direction: &'static str,
    pub slot: u32,
    pub truck: bool,
    pub vehicle: VehicleId,
    /// Citizen ID. Driving is the role this person has on this trip.
    pub driver: TravelerId,
}

/// Legacy Rust name for a committed demand event. Use `TripProposal` for input.
pub type Request = DemandEvent;

impl DemandEvent {
    fn commit(seed: i64, side: usize, p: SourceSlot) -> Result<Self, String> {
        let direction = DIRECTIONS[side];
        let key = json!([direction, p.slot]);
        Ok(Self {
            second: p.second,
            direction,
            slot: p.slot,
            truck: p.truck,
            vehicle: entity_id(seed, WORLD, "vehicle", &key)?.parse()?,
            driver: entity_id(seed, WORLD, CITIZEN, &key)?.parse()?,
        })
    }

    pub fn record(&self) -> Value {
        let created = |kind: &str, id: &dyn std::fmt::Display| {
            json!({
                "created_tick": self.second, "created_substep": 0, "id": id.to_string(), "type":kind
            })
        };
        json!({
            "class": if self.truck {"truck"} else {"car"},
            "direction": self.direction, "slot": self.slot, "second": self.second,
            "vehicle": created("vehicle", &self.vehicle),
            "driver": created(CITIZEN, &self.driver)
        })
    }
}

/// The stable key of a workday trip.
pub(crate) fn trip_key(side: usize, slot: u32) -> TripKey {
    TripKey {
        source: SOURCE.into(),
        key: format!("{}.{slot:06}", DIRECTIONS[side]),
    }
}

/// Direction and slot of a key from [`trip_key`].
pub(crate) fn slot_of(id: &TripKey) -> Option<(usize, u32)> {
    let (direction, digits) = id.key.split_once('.')?;
    let side = DIRECTIONS.iter().position(|&d| d == direction)?;
    Some((side, digits.parse().ok()?))
}

/// Committed demand as a trip for the run, with its original two IDs.
pub(crate) fn assigned(
    routes: &impl Routes,
    side: usize,
    event: &DemandEvent,
) -> Result<TripProposal, String> {
    let source = SourceSlot {
        slot: event.slot,
        second: event.second,
        truck: event.truck,
    };
    let mut proposal = proposed(routes, side, source)?;
    proposal.trip.vehicle_id = Some(event.vehicle);
    proposal.trip.traveler_ids.push(event.driver);
    Ok(proposal)
}

fn proposed(routes: &impl Routes, side: usize, p: SourceSlot) -> Result<TripProposal, String> {
    let (origin, destination) = routes.endpoints(side, p.slot)?;
    Ok(TripProposal {
        id: trip_key(side, p.slot),
        trip: VehicleTrip {
            origin: origin.into(),
            destination: destination.into(),
            vehicle_type: if p.truck { "truck" } else { "car" }.into(),
            desired_departure_time: p.second * STEPS,
            vehicle_id: None,
            traveler_ids: Vec::new(),
        },
    })
}

/// A checked proposal fits losslessly into the original compact slot form.
/// Its key fixes both endpoints and the legacy creation key. This adapter
/// accepts only unassigned trips, never an observation with resolved IDs.
fn checked(routes: &impl Routes, proposal: &TripProposal) -> Result<(usize, SourceSlot), String> {
    proposal.validate()?;
    let id = &proposal.id;
    if id.source != SOURCE {
        return Err(format!("Unknown workday source {}", id.source));
    }
    let (direction, digits) = id.key.split_once('.').ok_or("Missing workday slot")?;
    let side = DIRECTIONS
        .iter()
        .position(|&d| d == direction)
        .ok_or("Invalid workday direction")?;
    let slot = digits
        .parse::<u32>()
        .ok()
        .filter(|&n| digits.len() == 6 && n < source::DIRECTION_AADT[side])
        .ok_or_else(|| format!("Invalid workday slot {}", id.key))?;
    let trip = &proposal.trip;
    let time = trip.desired_departure_time;
    if time >= DAY * STEPS || !time.is_multiple_of(STEPS) {
        return Err(format!(
            "Expected a whole second within the workday for {}",
            id.key
        ));
    }
    if trip.vehicle_id.is_some() || !trip.traveler_ids.is_empty() {
        return Err(format!("Expected unassigned workday trip {}", id.key));
    }
    if routes.endpoints(side, slot)? != (trip.origin.as_str(), trip.destination.as_str()) {
        return Err(format!("Unexpected workday endpoints for {}", id.key));
    }
    let truck = match trip.vehicle_type.as_str() {
        "car" => false,
        "truck" => true,
        _ => return Err(format!("Unexpected workday vehicle type for {}", id.key)),
    };
    Ok((
        side,
        SourceSlot {
            slot,
            second: time / STEPS,
            truck,
        },
    ))
}

/// Resolve a closed external batch by logical key before creating any entities.
/// Arbitrary delivery order and exact retries leave the same directional
/// streams. The day runner merges the streams by second, then west before east.
pub(crate) fn submit_batch(
    seed: i64,
    routes: &impl Routes,
    proposals: impl IntoIterator<Item = Result<TripProposal, String>>,
) -> Result<[Vec<DemandEvent>; 2], String> {
    let mut slots = source::DIRECTION_AADT.map(|count| vec![None; count as usize]);
    for proposal in proposals {
        let proposal = proposal?;
        let (side, p) = checked(routes, &proposal)?;
        let entry = &mut slots[side][p.slot as usize];
        if entry.is_some_and(|prior| prior != p) {
            return Err(format!("Conflicting workday trip {}", proposal.id.key));
        }
        *entry = Some(p);
    }
    for (side, rows) in slots.iter().enumerate() {
        let mut previous = 0;
        for (slot, row) in rows.iter().enumerate() {
            let direction = DIRECTIONS[side];
            let p = row.ok_or_else(|| format!("Missing workday trip {direction}.{slot:06}"))?;
            if p.second < previous {
                return Err(format!("Out-of-order departure at {direction}.{slot:06}"));
            }
            previous = p.second;
        }
    }
    let mut events = source::DIRECTION_AADT.map(|count| Vec::with_capacity(count as usize));
    for (side, rows) in slots.into_iter().enumerate() {
        for p in rows.into_iter().flatten() {
            events[side].push(DemandEvent::commit(seed, side, p)?);
        }
    }
    Ok(events)
}

/// Generate unassigned full-day plans without submitting them.
pub fn proposals(
    seed: i64,
    workers: usize,
    emit: impl FnMut(TripProposal) -> Result<(), String>,
) -> Result<(), String> {
    generate(seed, workers, &crate::day::networks()?, emit)
}

/// Publish a v1 view of committed demand, preserving the original two IDs.
/// This is an observation only. Do not submit it as another departure.
pub fn committed_trips(
    seed: i64,
    workers: usize,
    mut emit: impl FnMut(TripProposal) -> Result<(), String>,
) -> Result<(), String> {
    let routes = crate::day::networks()?;
    generate(seed, workers, &routes, |mut proposal| {
        let (side, p) = checked(&routes, &proposal)?;
        let event = DemandEvent::commit(seed, side, p)?;
        proposal.trip.vehicle_id = Some(event.vehicle);
        proposal.trip.traveler_ids.push(event.driver);
        emit(proposal)
    })
}

/// Submit the generated full-day proposals and stream legacy demand events.
pub fn run(
    seed: i64,
    workers: usize,
    emit: impl FnMut(DemandEvent) -> Result<(), String>,
) -> Result<(), String> {
    run_on(seed, workers, &crate::day::networks()?, emit)
}

pub(crate) fn run_on(
    seed: i64,
    workers: usize,
    routes: &impl Routes,
    mut emit: impl FnMut(DemandEvent) -> Result<(), String>,
) -> Result<(), String> {
    generate(seed, workers, routes, |proposal| {
        let (side, p) = checked(routes, &proposal)?;
        emit(DemandEvent::commit(seed, side, p)?)
    })
}

fn batch(source: &mut Peekable<Source>, until: u32) -> Vec<SourceSlot> {
    let mut entries = Vec::new();
    while let Some(item) = source.next_if(|r| r.second < until) {
        entries.push(item);
    }
    entries
}

fn minutes() -> impl Iterator<Item = u32> {
    (1..=DAY / MINUTE).map(|i| i * MINUTE)
}

/// Advance both proposal sources in bounded windows. One worker computes
/// west then east locally. With two workers the second supplies eastbound
/// proposals over a rendezvous channel. The consumer sees the same order.
fn generate(
    seed: i64,
    workers: usize,
    routes: &impl Routes,
    mut emit: impl FnMut(TripProposal) -> Result<(), String>,
) -> Result<(), String> {
    if seed.unsigned_abs() >= 1_u64 << 53 || !matches!(workers, 1 | 2) {
        return Err("Expected a portable integer seed and one or two workers".into());
    }
    let mut west = Source::new(seed, "west")?.peekable();
    let mut east = Source::new(seed, "east")?.peekable();
    let mut drive = |next_east: &mut dyn FnMut(u32) -> Result<Vec<SourceSlot>, String>| {
        let mut counts = [0, 0];
        for end in minutes() {
            let w = batch(&mut west, end);
            let e = next_east(end)?;
            let mut streams = [w.into_iter().peekable(), e.into_iter().peekable()];
            for second in end - MINUTE..end {
                for (i, direction) in DIRECTIONS.into_iter().enumerate() {
                    while let Some(p) = streams[i].next_if(|p| p.second == second) {
                        if p.slot != counts[i] {
                            return Err(format!("Out-of-order {direction} slot at {second}"));
                        }
                        emit(proposed(routes, i, p)?)?;
                        counts[i] += 1;
                    }
                }
            }
            if streams.iter_mut().any(|s| s.peek().is_some()) {
                return Err(format!("Invalid departure window ending at {end}"));
            }
        }
        if counts != source::DIRECTION_AADT {
            return Err("Incomplete workday".into());
        }
        Ok(())
    };
    if workers == 1 {
        return drive(&mut |until| Ok(batch(&mut east, until)));
    }

    thread::scope(|scope| {
        let (tx, rx) = mpsc::sync_channel(0);
        let worker = scope.spawn(move || {
            for end in minutes() {
                if tx.send((end, batch(&mut east, end))).is_err() {
                    break;
                }
            }
        });
        let result = drive(&mut |expected| {
            let (end, items) = rx.recv().map_err(|_| "Missing eastbound proposals")?;
            if end != expected {
                return Err("Wrong minute from eastbound worker".into());
            }
            Ok(items)
        });
        // Also release a blocked sender when the caller stops consuming.
        drop(rx);
        worker.join().map_err(|_| "Eastbound worker failed")?;
        result
    })
}

/// Valid identities for tests that never look at them.
#[cfg(test)]
pub(crate) fn any_ids(slot: u32) -> (VehicleId, TravelerId) {
    let id = |kind| entity_id(0, "test", kind, &json!(slot)).expect("valid key");
    let (vehicle, driver) = (id("vehicle").parse(), id("citizen").parse());
    (vehicle.expect("vehicle"), driver.expect("citizen"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn driving_is_a_role_of_the_citizen() -> Result<(), String> {
        let event = DemandEvent::commit(
            42,
            0,
            SourceSlot {
                slot: 94,
                second: 225,
                truck: true,
            },
        )?;
        let row = event.record();
        assert_eq!(row["driver"]["type"], "citizen");
        assert_eq!(
            row["driver"]["id"],
            entity_id(42, WORLD, "citizen", &json!(["west", 94]))?
        );
        assert_eq!(
            row["vehicle"]["id"],
            "vehicle_20e30f2a-a948-4f46-aebd-5eeeacbd3522"
        );
        Ok(())
    }

    #[test]
    fn unordered_identical_trips_keep_distinct_keys_and_collapse_retries() -> Result<(), String> {
        let routes = crate::day::networks()?;
        let make = |side, slot| {
            proposed(
                &routes,
                side,
                SourceSlot {
                    slot,
                    second: 225,
                    truck: false,
                },
            )
        };
        let first = make(0, 0)?;
        let other = make(0, 600)?;
        assert_eq!(first.trip, other.trip);
        assert_ne!(first.id, other.id);
        let reversed = (0..2).rev().flat_map(|side| {
            (0..source::DIRECTION_AADT[side])
                .rev()
                .map(move |slot| make(side, slot))
        });
        let rows = submit_batch(
            42,
            &routes,
            [Ok(first)].into_iter().chain(reversed).chain([Ok(other)]),
        )?;
        assert_eq!(rows.each_ref().map(Vec::len), [117_000, 114_000]);
        let west = &rows[0];
        assert_ne!(west[0].vehicle, west[600].vehicle);
        assert_ne!(west[0].driver, west[600].driver);
        assert_eq!(west[0].second, 225);
        assert_eq!(
            west[0].vehicle.to_string(),
            "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e"
        );
        Ok(())
    }

    #[test]
    fn incompatible_or_conflicting_plans_fail_before_movement() -> Result<(), String> {
        let routes = crate::day::networks()?;
        let make = |slot, second| {
            proposed(
                &routes,
                0,
                SourceSlot {
                    slot,
                    second,
                    truck: true,
                },
            )
        };
        let first = make(0, 225)?;
        let mut wrong = first.clone();
        wrong.trip.destination = "east.ybi.exit".into();
        assert!(checked(&routes, &wrong).is_err());
        wrong = first.clone();
        wrong.trip.vehicle_id = Some("vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e".parse()?);
        assert!(checked(&routes, &wrong).is_err());
        wrong = first.clone();
        for time in [1, DAY * STEPS, u32::MAX] {
            wrong.trip.desired_departure_time = time;
            assert!(checked(&routes, &wrong).is_err());
        }
        wrong = first.clone();
        for key in [
            "west.0",
            "west.117000",
            "east.114000",
            "west.+00000",
            "north.000000",
        ] {
            key.clone_into(&mut wrong.id.key);
            assert!(checked(&routes, &wrong).is_err());
        }
        for (next, reason) in [
            (make(0, 226)?, "Conflicting workday trip west.000000"),
            (make(1, 224)?, "Out-of-order departure at west.000001"),
            (first.clone(), "Missing workday trip west.000001"),
        ] {
            let error = submit_batch(42, &routes, [Ok(first.clone()), Ok(next)]).unwrap_err();
            assert_eq!(error, reason);
        }
        Ok(())
    }

    #[test]
    fn worker_streams_match_across_minute_and_hour_boundaries() -> Result<(), String> {
        fn first(seed: i64, workers: usize) -> Result<Vec<DemandEvent>, String> {
            let mut rows = Vec::new();
            let result = run(seed, workers, |r| {
                if r.second >= 3660 {
                    return Err("stop".into());
                }
                rows.push(r);
                Ok(())
            });
            if result != Err("stop".into()) {
                return Err("Expected early cancellation".into());
            }
            Ok(rows)
        }
        let rows = first(-42, 1)?;
        assert_eq!(rows, first(-42, 2)?);
        assert_ne!(rows, first(42, 2)?);
        assert!(rows.iter().any(|r| r.second >= 3600));
        let key = |r: &DemandEvent| (r.second, r.direction == "east", r.slot);
        assert!(rows.windows(2).all(|pair| key(&pair[0]) < key(&pair[1])));
        Ok(())
    }

    #[test]
    fn reject_invalid_configuration_before_output() {
        for (seed, n) in [(0, 0), (42, 3), (i64::MIN, 1), (1_i64 << 53, 2)] {
            let mut called = false;
            assert!(
                run(seed, n, |_| {
                    called = true;
                    Ok(())
                })
                .is_err()
            );
            assert!(!called);
        }
    }
}
