//! Deterministic departure schedules and VehicleTrip v1 proposals.
//!
//! The study supplies the simulation seed, time grid and volumes. Generating
//! proposals neither creates vehicles nor says when they enter the network.
#![forbid(unsafe_code)]

mod sequential;

use citiesspire_traffic_trip::{TripKey, TripProposal, VehicleTrip, is_token};
pub use sequential::SequentialSchedule;
use sha2::{Digest, Sha512};
use std::iter::FusedIterator;

/// One logical source for one origin, destination and vehicle type.
/// Each count covers an equal interval, starting at movement zero.
/// Give distinct profiles distinct source tokens within a simulation.
#[derive(Clone, Copy, Debug)]
pub struct Profile<'a> {
    pub source: &'a str,
    pub origin: &'a str,
    pub destination: &'a str,
    pub vehicle_type: &'a str,
    pub steps_per_interval: u32,
    pub counts: &'a [u32],
}

impl Profile<'_> {
    /// Stream in interval and ordinal order, with zero-based decimal keys
    /// `interval.ordinal`. Equal times are allowed. Consumers resolve ties by
    /// the contract's ASCII key order, independently of delivery order.
    ///
    /// Pass the simulation's one seed. Reject malformed profiles before output.
    pub fn generate(self, seed: i64) -> Result<impl FusedIterator<Item = TripProposal>, String> {
        if ![
            self.source,
            self.origin,
            self.destination,
            self.vehicle_type,
        ]
        .into_iter()
        .all(is_token)
        {
            return Err("Expected valid source, endpoint and vehicle type tokens".into());
        }
        let events = schedule(seed, self.steps_per_interval, self.counts)?;
        Ok(events.map(move |event| {
            let key = format!("{}.{}", event.interval, event.ordinal);
            let jitter = departure_draw(seed, self.source, &key, event.width);
            TripProposal {
                id: TripKey {
                    source: self.source.to_owned(),
                    key,
                },
                trip: VehicleTrip {
                    origin: self.origin.into(),
                    destination: self.destination.into(),
                    vehicle_type: self.vehicle_type.to_owned(),
                    desired_departure_time: event.at(jitter),
                    vehicle_id: None,
                    traveler_ids: Vec::new(),
                },
            }
        }))
    }
}

/// Version 1 uses RustCrypto SHA-512 (see CREDITS.md) over the ASCII label
/// below. Interpret the leading 32 bits as a big-endian binary fraction,
/// multiply by the interval width and round down. No shared draw position.
fn departure_draw(seed: i64, source: &str, key: &str, width: u32) -> u32 {
    let digest = Sha512::digest(format!("departure-v1:{seed}:{source}:{key}"));
    let draw = u32::from_be_bytes([digest[0], digest[1], digest[2], digest[3]]);
    ((u64::from(draw) * u64::from(width)) >> 32) as u32
}

struct Event {
    interval: u32,
    width: u32,
    count: u32,
    ordinal: u32,
}

impl Event {
    /// Divide each interval into equal parts, then jitter within each part.
    /// The last numerator is at most count * width - 1. Use u64 throughout
    /// the division so even the widest valid interval cannot wrap.
    fn at(&self, jitter: u32) -> u32 {
        debug_assert!(jitter < self.width);
        let numerator = u64::from(self.ordinal) * u64::from(self.width) + u64::from(jitter);
        let offset = numerator / u64::from(self.count);
        #[expect(
            clippy::cast_possible_truncation,
            reason = "offset < width by construction"
        )]
        let offset = offset as u32;
        self.interval * self.width + offset
    }
}

struct Schedule {
    width: u32,
    counts: Vec<u32>,
    interval: usize,
    ordinal: u32,
}

fn schedule(seed: i64, width: u32, counts: &[u32]) -> Result<Schedule, String> {
    if seed.unsigned_abs() >= 1_u64 << 53 {
        return Err("Expected a portable integer seed".into());
    }
    if width == 0 || counts.len() as u64 > (1_u64 << 32) / u64::from(width) {
        return Err("Expected positive intervals within the movement index range".into());
    }
    // Copy only the interval counts so a stream can outlive its input slice.
    Ok(Schedule {
        width,
        counts: counts.to_vec(),
        interval: 0,
        ordinal: 0,
    })
}

impl Iterator for Schedule {
    type Item = Event;

    fn next(&mut self) -> Option<Event> {
        while self.ordinal == *self.counts.get(self.interval)? {
            self.interval += 1;
            self.ordinal = 0;
        }
        let event = Event {
            interval: u32::try_from(self.interval).ok()?,
            width: self.width,
            count: self.counts[self.interval],
            ordinal: self.ordinal,
        };
        self.ordinal += 1;
        Some(event)
    }
}

impl FusedIterator for Schedule {}

#[cfg(test)]
mod tests {
    use super::*;

    const CLINIC: Profile<'static> = Profile {
        source: "clinic",
        origin: "pine",
        destination: "birch",
        vehicle_type: "van",
        steps_per_interval: 3_600,
        counts: &[2, 0, 3],
    };

    #[test]
    fn keyed_departures_match_reference_and_leave_identity_unassigned() -> Result<(), String> {
        // Independent SHA-512 reference for departure-v1:-7:clinic:0.0:
        // prefix 79,314,475 / 2^32 * 3,600 floors to 66. The first of two
        // departures in interval zero is therefore due at movement 33.
        assert_eq!(departure_draw(-7, "clinic", "0.0", 3_600), 66);
        let trips: Vec<_> = CLINIC.generate(-7)?.collect();
        let observed: Vec<_> = trips
            .iter()
            .map(|p| (p.id.key.as_str(), p.trip.desired_departure_time))
            .collect();
        assert_eq!(
            observed,
            [
                ("0.0", 33),
                ("0.1", 2993),
                ("2.0", 7694),
                ("2.1", 8728),
                ("2.2", 10396)
            ]
        );
        for p in &trips {
            p.validate()?;
            assert_eq!(p.id.source, "clinic");
            assert_eq!(p.trip.origin, "pine".into());
            assert_eq!(p.trip.destination, "birch".into());
            assert_eq!(p.trip.vehicle_type, "van");
            assert_eq!(p.trip.vehicle_id, None);
            assert!(p.trip.traveler_ids.is_empty());
        }
        assert!(CLINIC.generate(-7)?.eq(trips.iter().cloned()));
        assert!(CLINIC.generate(7)?.ne(trips));
        Ok(())
    }

    #[test]
    fn extra_departures_do_not_shift_later_draws() -> Result<(), String> {
        let busier = Profile {
            counts: &[2, 4, 3],
            ..CLINIC
        };
        assert!(
            CLINIC
                .generate(-7)?
                .skip(2)
                .eq(busier.generate(-7)?.skip(6))
        );
        Ok(())
    }

    #[test]
    fn movement_limits_and_equal_times() -> Result<(), String> {
        let profile = Profile {
            counts: &[0, 3],
            steps_per_interval: 1,
            ..CLINIC
        };
        assert!(
            profile
                .generate(0)?
                .map(|p| p.trip.desired_departure_time)
                .eq([1, 1, 1])
        );
        let last = Event {
            interval: 1,
            width: 1 << 31,
            count: u32::MAX,
            ordinal: u32::MAX - 1,
        };
        assert_eq!(last.at(last.width - 1), u32::MAX);
        assert!(
            Profile {
                steps_per_interval: 1 << 31,
                ..profile
            }
            .generate(0)
            .is_ok()
        );
        assert!(
            Profile {
                counts: &[],
                ..CLINIC
            }
            .generate(0)?
            .next()
            .is_none()
        );
        Ok(())
    }

    #[test]
    fn reject_bad_tokens_time_grid_or_seed_before_output() {
        for profile in [
            Profile {
                source: "",
                ..CLINIC
            },
            Profile {
                origin: "bad entry",
                ..CLINIC
            },
            Profile {
                destination: ":",
                ..CLINIC
            },
            Profile {
                vehicle_type: "two/three",
                ..CLINIC
            },
            Profile {
                steps_per_interval: 0,
                ..CLINIC
            },
            Profile {
                steps_per_interval: 1 << 31,
                ..CLINIC
            },
        ] {
            assert!(profile.generate(0).is_err());
        }
        for seed in [i64::MIN, -(1_i64 << 53), 1_i64 << 53] {
            assert!(CLINIC.generate(seed).is_err());
        }
    }
}
