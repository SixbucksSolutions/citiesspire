//! Synthetic #0051 departures on the bay-workday clock, independent of movement.
//! Sources generate proposals. Only the ordered commit creates entities.
mod source;

use crate::identity::entity_id;
use serde_json::{Value, json};
use source::{Proposal, Source};
use std::{iter::Peekable, sync::mpsc, thread};

const DAY: u32 = 86_400;
const MINUTE: u32 = 60;
const WORLD: &str = "bay-workday";
const CITIZEN: &str = "citizen";

/// One committed request. Both entities enter at the requested second,
/// before any admission or interaction with an actual road.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Request {
    pub second: u32,
    pub direction: &'static str,
    pub slot: u32,
    pub truck: bool,
    pub vehicle: String,
    /// Citizen ID. Driving is the role this person has on this trip.
    pub driver: String,
}

impl Request {
    fn commit(seed: i64, direction: &'static str, p: Proposal) -> Result<Self, String> {
        let key = json!([direction, p.slot]);
        Ok(Self {
            second: p.second,
            direction,
            slot: p.slot,
            truck: p.truck,
            vehicle: entity_id(seed, WORLD, "vehicle", &key)?,
            driver: entity_id(seed, WORLD, CITIZEN, &key)?,
        })
    }

    pub fn record(&self) -> Value {
        let created = |kind: &str, id: &str| {
            json!({
                "created_tick": self.second, "created_substep": 0, "id": id, "type":kind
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

fn batch(source: &mut Peekable<Source>, until: u32) -> Vec<Proposal> {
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
pub fn run(
    seed: i64,
    workers: usize,
    mut emit: impl FnMut(Request) -> Result<(), String>,
) -> Result<(), String> {
    if seed.unsigned_abs() >= 1_u64 << 53 || !matches!(workers, 1 | 2) {
        return Err("Expected a portable integer seed and one or two workers".into());
    }
    let mut west = Source::new(seed, "west")?.peekable();
    let mut east = Source::new(seed, "east")?.peekable();
    let mut drive = |next_east: &mut dyn FnMut(u32) -> Result<Vec<Proposal>, String>| {
        let mut counts = [0, 0];
        for end in minutes() {
            let w = batch(&mut west, end);
            let e = next_east(end)?;
            let mut streams = [w.into_iter().peekable(), e.into_iter().peekable()];
            for second in end - MINUTE..end {
                for (i, direction) in ["west", "east"].into_iter().enumerate() {
                    while let Some(p) = streams[i].next_if(|p| p.second == second) {
                        if p.slot != counts[i] {
                            return Err(format!("Out-of-order {direction} slot at {second}"));
                        }
                        emit(Request::commit(seed, direction, p)?)?;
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn driving_is_a_role_of_the_citizen() -> Result<(), String> {
        let request = Request::commit(
            42,
            "west",
            Proposal {
                slot: 94,
                second: 225,
                truck: true,
            },
        )?;
        let row = request.record();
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
    fn worker_streams_match_across_minute_and_hour_boundaries() -> Result<(), String> {
        fn first(seed: i64, workers: usize) -> Result<Vec<Request>, String> {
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
        let key = |r: &Request| (r.second, r.direction == "east", r.slot);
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
