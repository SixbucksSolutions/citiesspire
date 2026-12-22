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
//! The shared scheduler preserves the original Python-compatible draws.
//! <https://dot.ca.gov/programs/traffic-operations/census>
use super::WORLD;
use citiesspire_traffic_demand::SequentialSchedule;
use std::array;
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
pub(super) struct Source(SequentialSchedule);

impl Source {
    /// Construct a deterministic departure stream for `"west"` or `"east"`.
    pub(super) fn new(seed: i64, direction: &'static str) -> Result<Self, String> {
        let direction_index = match direction {
            "west" => 0,
            "east" => 1,
            _ => return Err("Expected west or east".into()),
        };
        let truck_counts = allocate(TRUCK_AADT, DIRECTION_AADT);
        SequentialSchedule::new(
            seed,
            WORLD,
            direction,
            ["arrivals", "trucks"],
            SECONDS_PER_HOUR,
            &profile(direction_index),
            truck_counts[direction_index],
        )
        .map(Self)
    }
}

impl Iterator for Source {
    type Item = Proposal;

    fn next(&mut self) -> Option<Self::Item> {
        let (slot, second, truck) = self.0.next()?;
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
