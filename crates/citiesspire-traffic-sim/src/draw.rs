//! Repeatable random choices.
use serde_json::json;

/// Pick one of `choices` by a stable key. Each decision names its purpose and
/// its own key, so another draw anywhere else cannot change this one. The
/// run's one seed is the only source of randomness. See ADR0011.
pub(crate) fn draw(seed: i64, purpose: &str, key: &[&str], choices: usize) -> usize {
    let payload = json!(["draw-v1", seed, purpose, key]).to_string();
    let hash = blake2s_simd::Params::new()
        .hash_length(8)
        .hash(payload.as_bytes());
    let mut bytes = [0_u8; 8];
    bytes.copy_from_slice(hash.as_bytes());
    // Scale the leading 64 bits as a fraction of the choices.
    #[expect(
        clippy::cast_possible_truncation,
        reason = "the product of a fraction below one and `choices` is below `choices`"
    )]
    let pick = ((u128::from(u64::from_be_bytes(bytes)) * choices as u128) >> 64) as usize;
    pick
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Reference draws for other bindings. Changing one changes every run.
    #[test]
    fn draws_are_pinned() {
        let draws = |seed, key: &str| {
            [2, 3, 5, 1_000_000].map(|n| draw(seed, "route-choice", &["people", key, "1"], n))
        };
        assert_eq!(draws(42, "a"), [1, 2, 4, 916642]);
        assert_eq!(draws(42, "b"), [1, 2, 4, 922415]);
        assert_eq!(draws(-7, "a"), [1, 2, 4, 844765]);
    }
}
