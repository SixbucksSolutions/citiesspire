//! Stable simulation identity compatible with the Python reference.
use serde_json::{Value, json};
use uuid::{Builder, Uuid};

/// Preserve Python's UUID(bytes=digest, version=4) layout. The builder uses
/// the supplied bytes and never draws fresh randomness.
pub(crate) fn digest_uuid(payload: &[u8]) -> Uuid {
    let hash = blake2s_simd::Params::new().hash_length(16).hash(payload);
    let mut bytes = [0_u8; 16];
    bytes.copy_from_slice(hash.as_bytes());
    Builder::from_random_bytes(bytes).into_uuid()
}

/// Derive an entity ID from its immutable creation key.
/// Arrays represent Python tuple keys; nested arrays and other JSON types are invalid.
pub fn entity_id(seed: i64, world: &str, kind: &str, key: &Value) -> Result<String, String> {
    fn part(value: &Value) -> bool {
        value.as_i64().is_some()
            || value.as_u64().is_some()
            || value.as_str().is_some_and(|text| !text.is_empty())
    }
    let valid_key = key.as_array().map_or_else(
        || part(key),
        |parts| !parts.is_empty() && parts.iter().all(part),
    );
    if world.trim().is_empty() || kind.trim().is_empty() || !valid_key {
        return Err("Expected a seed, world, entity type and stable creation key".into());
    }
    let mut label = String::new();
    for character in kind.chars().flat_map(char::to_lowercase) {
        if character.is_ascii_lowercase() || character.is_ascii_digit() {
            label.push(character);
        } else if !label.ends_with('_') && !label.is_empty() {
            label.push('_');
        }
    }
    let label = label.trim_end_matches('_');
    if label.is_empty() {
        return Err("Expected an ID kind".into());
    }
    if matches!(kind, "session" | "run" | "difference") {
        return Err("Recording identity kinds require UUIDv7".into());
    }
    let payload = if kind == "vehicle"
        && world == "peninsula"
        && (key.as_i64().is_some() || key.as_u64().is_some())
    {
        format!("vehicle-id-v1/{seed}/{key}").into_bytes()
    } else {
        serde_json::to_vec(&json!(["entity-v1", world, seed, kind, key]))
            .map_err(|error| error.to_string())?
    };
    let id = digest_uuid(&payload);
    let prefix = if kind == "fork" { "decision" } else { label };
    Ok(format!("{prefix}_{id}"))
}
