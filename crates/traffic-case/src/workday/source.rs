//! Native single-direction Bay Bridge workday demand generator.
//!
//! Uses selected 2024 Caltrans Traffic Census counts (see `CREDITS.md` under
//! "Caltrans Bay Bridge counts" and `docs/bay-workday.md`): 231,000 daily
//! vehicles split 117,000 westbound and 114,000 eastbound, 5,960 trucks on the
//! toll plaza back leg, and directional peak hours of 9,368 westbound
//! (04:00-05:00) and 8,542 eastbound (13:00-14:00). Hourly shapes outside those
//! two reported maxima are synthetic CitiesSpire estimates; Caltrans did not
//! supply or validate this simulation.
//!
//! Uses `rand_mt` (MT19937) and RustCrypto `sha2` (`Sha512`) to match the
//! Python 3.15 `random.Random(str)` seeding (version 2), `_randbelow`, and
//! large-population `sample` behavior independently from specification.

//! https://dot.ca.gov/programs/traffic-operations/census
//! https://docs.rs/rand_mt/6.1.0/rand_mt/struct.Mt.html
//! https://docs.rs/sha2/0.11.3/sha2/
//! https://docs.python.org/3.15/library/random.html
use super::WORLD;
use rand_mt::Mt;
use sha2::{Digest, Sha512};
use std::array;
use std::collections::BTreeSet;
use std::iter::FusedIterator;

const HOURS: usize = 24;
const SECONDS_PER_HOUR: u32 = 3_600;
const TRUCK_AADT: u32 = 5_960;
pub(super) const DIRECTION_AADT: [u32; 2] = [117_000, 114_000];
const PEAK_HOURS: [(usize, u32); 2] = [(4, 9_368), (13, 8_542)];

const WEST_WEIGHTS: [u32; HOURS] = [
    1_800, 1_100, 2_000, 6_000, 0, 9_000, 8_500, 8_000, 7_500, 7_200, 5_800, 5_600, 5_800, 6_200,
    6_800, 7_800, 8_500, 8_200, 6_500, 4_700, 3_600, 2_800, 2_300, 1_900,
];

const EAST_WEIGHTS: [u32; HOURS] = [
    1_800, 1_200, 900, 900, 1_300, 2_600, 4_800, 7_000, 7_600, 6_200, 6_400, 7_500, 8_000, 0,
    8_500, 8_500, 8_400, 8_300, 7_800, 6_200, 4_500, 3_400, 2_600, 2_100,
];

/// Single proposed departure for one direction of the synthetic workday.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) struct Proposal {
    pub(super) slot: u32,
    pub(super) second: u32,
    pub(super) truck: bool,
}

/// On-demand generator of seeded departures for one bridge direction.
pub(super) struct Source {
    hours: [u32; HOURS],
    hour: u8,
    ordinal: u32,
    slot: u32,
    arrivals: Mt,
    trucks: BTreeSet<u32>,
}

impl Source {
    /// Construct a deterministic departure stream for `"west"` or `"east"`.
    pub(super) fn new(seed: i64, direction: &'static str) -> Result<Self, String> {
        let direction_index = match direction {
            "west" => 0,
            "east" => 1,
            _ => return Err("Expected west or east".into()),
        };
        let hours = profile(direction_index);
        let total = DIRECTION_AADT[direction_index];
        let truck_counts = allocate(TRUCK_AADT, DIRECTION_AADT);
        let arrivals = seeded_mt(&format!("{WORLD}:arrivals:{seed}:{direction}"));
        let mut trucks_rng = seeded_mt(&format!("{WORLD}:trucks:{seed}:{direction}"));
        let trucks = sample_trucks(&mut trucks_rng, total, truck_counts[direction_index]);
        Ok(Self {
            hours,
            hour: 0,
            ordinal: 0,
            slot: 0,
            arrivals,
            trucks,
        })
    }
}

impl Iterator for Source {
    type Item = Proposal;

    fn next(&mut self) -> Option<Self::Item> {
        while usize::from(self.hour) < HOURS && self.ordinal >= self.hours[usize::from(self.hour)] {
            self.hour += 1;
            self.ordinal = 0;
        }
        let count = *self.hours.get(usize::from(self.hour))?;
        let hour = u32::from(self.hour);
        let jitter = randbelow(&mut self.arrivals, SECONDS_PER_HOUR);
        let second = hour * SECONDS_PER_HOUR + (self.ordinal * SECONDS_PER_HOUR + jitter) / count;
        let slot = self.slot;
        let truck = self.trucks.contains(&slot);
        self.ordinal += 1;
        self.slot += 1;
        Some(Proposal {
            slot,
            second,
            truck,
        })
    }
}

impl FusedIterator for Source {}

/// The largest products in these two profiles are 107632 * 9000
/// and 5960 * 117000. Both fit in u32.
fn allocate<const N: usize>(total: u32, weights: [u32; N]) -> [u32; N] {
    let denominator: u32 = weights.iter().sum();
    let mut counts = weights.map(|w| total * w / denominator);
    let mut ranked = array::from_fn::<usize, N, _>(|index| index);
    // Stable sorting keeps the first direction or hour ahead on equal remainders.
    ranked.sort_by_key(|&i| std::cmp::Reverse(total * weights[i] % denominator));
    let mut remaining = total - counts.iter().sum::<u32>();
    for index in ranked {
        if remaining == 0 {
            break;
        }
        counts[index] += 1;
        remaining -= 1;
    }
    counts
}

fn profile(direction_index: usize) -> [u32; HOURS] {
    let (peak_hour, peak_count) = PEAK_HOURS[direction_index];
    let weights = if direction_index == 0 {
        WEST_WEIGHTS
    } else {
        EAST_WEIGHTS
    };
    let mut counts = allocate(DIRECTION_AADT[direction_index] - peak_count, weights);
    counts[peak_hour] = peak_count;
    counts
}

/// Convert unsigned big-endian bytes to least-significant-first `u32` limbs.
fn bytes_to_limbs(bytes: &[u8]) -> Vec<u32> {
    let start = bytes
        .iter()
        .position(|&byte| byte != 0)
        .unwrap_or(bytes.len());
    let trimmed = &bytes[start..];
    if trimmed.is_empty() {
        return vec![0];
    }
    trimmed
        .rchunks(4)
        .map(|chunk| {
            chunk
                .iter()
                .fold(0_u32, |acc, &byte| (acc << 8) | u32::from(byte))
        })
        .collect()
}

/// Seed MT19937 using Python 3.15 `random.Random(str)` version 2 semantics.
fn seeded_mt(label: &str) -> Mt {
    let mut bytes = Vec::with_capacity(label.len() + 64);
    bytes.extend_from_slice(label.as_bytes());
    let digest = Sha512::digest(label.as_bytes());
    bytes.extend_from_slice(digest.as_ref());
    Mt::new_with_key(bytes_to_limbs(&bytes))
}

/// Draw uniformly in `0..bound` using the high `bit_length(bound)` bits with rejection.
fn randbelow(rng: &mut Mt, bound: u32) -> u32 {
    debug_assert!(bound > 0);
    let shift = bound.leading_zeros();
    loop {
        let candidate = rng.next_u32() >> shift;
        if candidate < bound {
            return candidate;
        }
    }
}

/// As in the reference for these population sizes, repeat only duplicate
/// draws. Retain the truck slots, never the full sequence of requests.
fn sample_trucks(rng: &mut Mt, total: u32, count: u32) -> BTreeSet<u32> {
    let mut slots = BTreeSet::new();
    for _ in 0..count {
        while !slots.insert(randbelow(rng, total)) {}
    }
    slots
}

#[cfg(test)]
mod tests {
    use super::*;

    const DAY: u32 = 86_400;

    #[test]
    fn rejects_invalid_direction() {
        assert!(Source::new(42, "north").is_err());
        assert!(Source::new(42, "").is_err());
        assert!(Source::new(-1, "West").is_err());
    }

    #[test]
    fn largest_remainder_breaks_ties_for_earlier_entries() {
        assert_eq!(allocate(5, [1, 1, 1]), [2, 2, 1]);
        assert_eq!(allocate(1, [1, 1, 1]), [1, 0, 0]);
        assert_eq!(allocate(TRUCK_AADT, DIRECTION_AADT), [3_019, 2_941]);
    }

    #[test]
    fn big_endian_bytes_convert_to_least_significant_limbs() {
        assert_eq!(bytes_to_limbs(&[]), vec![0]);
        assert_eq!(bytes_to_limbs(&[0, 0, 0]), vec![0]);
        assert_eq!(bytes_to_limbs(&[0, 0, 1]), vec![1]);
        assert_eq!(
            bytes_to_limbs(&[0x01, 0x23, 0x45, 0x67, 0x89]),
            vec![0x2345_6789, 0x01]
        );
    }

    #[test]
    fn west_and_east_totals_peaks_and_sequence() -> Result<(), String> {
        let cases = [
            ("west", 117_000_u32, 3_019_u32, 4_usize, 9_368_u32),
            ("east", 114_000_u32, 2_941_u32, 13_usize, 8_542_u32),
        ];
        for (direction, expected_total, expected_trucks, peak_hour, expected_peak) in cases {
            let mut source = Source::new(42, direction)?;
            let mut hourly = [0_u32; HOURS];
            let mut count = 0_u32;
            let mut trucks = 0_u32;
            let mut prev_second = 0_u32;
            for proposal in &mut source {
                assert_eq!(proposal.slot, count);
                assert!(proposal.second >= prev_second);
                assert!(proposal.second < DAY);
                let hour = usize::try_from(proposal.second / SECONDS_PER_HOUR)
                    .map_err(|_| "Invalid hour")?;
                assert!(hour < HOURS);
                hourly[hour] += 1;
                if proposal.truck {
                    trucks += 1;
                }
                prev_second = proposal.second;
                count += 1;
            }
            assert_eq!(count, expected_total);
            assert_eq!(trucks, expected_trucks);
            assert_eq!(hourly[peak_hour], expected_peak);
            assert_eq!(source.next(), None);
        }
        Ok(())
    }

    #[test]
    fn negative_seed_is_deterministic_and_distinct() -> Result<(), String> {
        let first: Vec<Proposal> = Source::new(-7, "west")?.take(64).collect();
        let second: Vec<Proposal> = Source::new(-7, "west")?.take(64).collect();
        let positive: Vec<Proposal> = Source::new(7, "west")?.take(64).collect();
        assert_eq!(first, second);
        assert_ne!(first, positive);
        Ok(())
    }
}
