//! Compatibility scheduler for established studies with sequential draws.
//! New profiles use keyed departure draws in [`crate::Profile`].
//!
//! CitiesSpire independently implemented Python 3.15 `random.Random(str)`
//! version 2, `_randbelow` and large-population `sample` behavior. Thanks to
//! the Python Software Foundation and CPython contributors, the rand_mt
//! developers and Ryan Lopopolo, and the RustCrypto sha2 contributors.
//! See CREDITS.md and THIRD_PARTY_NOTICES.txt.
//!
//! <https://docs.python.org/3.15/library/random.html>
//! <https://docs.rs/rand_mt/6.1.0/rand_mt/struct.Mt.html>
//! <https://docs.rs/sha2/0.11.3/sha2/>
use super::{Schedule, schedule};
use citiesspire_traffic_trip::is_token;
use rand_mt::Mt;
use sha2::{Digest, Sha512};
use std::collections::BTreeSet;
use std::iter::FusedIterator;

/// Stratified times and a fixed-size sample of departures, in stream order.
/// This preserves legacy sequential draws. Adding an event can change later
/// results within the same stream.
pub struct SequentialSchedule {
    events: Schedule,
    timing: Mt,
    selected: BTreeSet<u32>,
    index: u32,
}

impl SequentialSchedule {
    /// Pass the simulation seed and two distinct purposes for timing and
    /// selection. Each label is `namespace:purpose:seed:group`. The scenario
    /// interprets membership in the sample and assigns logical keys.
    pub fn new(
        seed: i64,
        namespace: &str,
        group: &str,
        [timing, selection]: [&str; 2],
        steps_per_interval: u32,
        counts: &[u32],
        sample_size: u32,
    ) -> Result<Self, String> {
        if timing == selection
            || ![namespace, group, timing, selection]
                .into_iter()
                .all(is_token)
        {
            return Err("Expected valid tokens with distinct draw purposes".into());
        }
        let events = schedule(seed, steps_per_interval, counts)?;
        let total = counts
            .iter()
            .copied()
            .try_fold(0_u32, u32::checked_add)
            .ok_or("Sequential population exceeds u32")?;
        if sample_size > total {
            return Err("Sample exceeds population".into());
        }
        let stream = |purpose| seeded_mt(&format!("{namespace}:{purpose}:{seed}:{group}"));
        Ok(Self {
            events,
            timing: stream(timing),
            selected: sample(&mut stream(selection), total, sample_size),
            index: 0,
        })
    }
}

impl Iterator for SequentialSchedule {
    /// Zero-based index, departure time in steps and sample membership.
    type Item = (u32, u32, bool);

    fn next(&mut self) -> Option<Self::Item> {
        let event = self.events.next()?;
        let time = event.at(randbelow(&mut self.timing, event.width));
        let index = self.index;
        self.index += 1;
        Some((index, time, self.selected.contains(&index)))
    }
}

impl FusedIterator for SequentialSchedule {}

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

/// As in the reference for large populations, repeat only duplicate
/// draws. Retain the selected indices, never the full sequence of requests.
fn sample(rng: &mut Mt, total: u32, count: u32) -> BTreeSet<u32> {
    let mut slots = BTreeSet::new();
    for _ in 0..count {
        while !slots.insert(randbelow(rng, total)) {}
    }
    slots
}

#[cfg(test)]
mod tests {
    use super::*;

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
    fn rejects_impossible_selection_or_ambiguous_streams() {
        for (counts, sample_size) in [(&[0, 0], 1), (&[2, 3], 6), (&[u32::MAX, 1], 0)] {
            assert!(
                SequentialSchedule::new(0, "town", "a", ["time", "mix"], 1, counts, sample_size)
                    .is_err()
            );
        }
        assert!(SequentialSchedule::new(0, "town", "a", ["mix", "mix"], 1, &[1], 1).is_err());
    }
}
