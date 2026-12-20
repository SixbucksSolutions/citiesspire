//! Stable simulation identity compatible with the Python reference.
use serde_json::{Value, json};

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
    let hash = blake2s_simd::Params::new().hash_length(16).hash(&payload);
    let mut bytes = [0_u8; 16];
    bytes.copy_from_slice(hash.as_bytes());
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    let hex: String = bytes.iter().map(|byte| format!("{byte:02x}")).collect();
    let prefix = if kind == "fork" { "decision" } else { label };
    Ok(format!(
        "{prefix}_{}-{}-{}-{}-{}",
        &hex[..8],
        &hex[8..12],
        &hex[12..16],
        &hex[16..20],
        &hex[20..]
    ))
}

fn replace(
    target: &mut Value,
    seed: i64,
    world: &str,
    kind: &str,
    key: &Value,
    path: &str,
) -> Result<(), String> {
    let generated = entity_id(seed, world, kind, key)?;
    if target.as_str() != Some(generated.as_str()) {
        return Err(format!("Identity mismatch at {path}: expected {generated}"));
    }
    *target = Value::String(generated);
    Ok(())
}

/// Recompute every authored identity in a shape-validated v1 case.
pub fn regenerate(doc: &mut Value) -> Result<(), String> {
    let seed = doc["seed"].as_i64().ok_or("Expected integer case seed")?;
    let world = doc["body"]["creation"]["world"]
        .as_str()
        .ok_or("Expected creation world")?
        .to_owned();
    let body = &mut doc["body"];
    if let Some(requests) = body["inputs"]
        .get_mut("requests")
        .and_then(Value::as_array_mut)
    {
        for (index, request) in requests.iter_mut().enumerate() {
            let key = request
                .get("creation_key")
                .unwrap_or(&request["slot"])
                .clone();
            replace(
                &mut request["id"],
                seed,
                &world,
                "vehicle",
                &key,
                &format!("body.inputs.requests[{index}].id"),
            )?;
        }
    }
    for collection in ["requests", "vehicles"] {
        if let Some(rows) = body["creation"]
            .get_mut(collection)
            .and_then(Value::as_array_mut)
        {
            for (index, row) in rows.iter_mut().enumerate() {
                let key = row["key"].clone();
                replace(
                    &mut row["id"],
                    seed,
                    &world,
                    "vehicle",
                    &key,
                    &format!("body.creation.{collection}[{index}].id"),
                )?;
            }
        }
    }
    if let Some(roads) = body["creation"]
        .get_mut("roads")
        .and_then(Value::as_object_mut)
    {
        for (name, id) in roads {
            replace(
                id,
                seed,
                &world,
                "road",
                &json!(name),
                &format!("body.creation.roads.{name}"),
            )?;
        }
    }
    if let Some(segments) = body["paths"]
        .get_mut("segments")
        .and_then(Value::as_array_mut)
    {
        for (index, segment) in segments.iter_mut().enumerate() {
            let key = segment
                .get("key")
                .cloned()
                .unwrap_or_else(|| json!([segment["from"], segment["to"], segment["road_class"]]));
            replace(
                &mut segment["id"],
                seed,
                &world,
                "segment",
                &key,
                &format!("body.paths.segments[{index}].id"),
            )?;
            if let Some(lanes) = segment.get_mut("lanes").and_then(Value::as_array_mut) {
                for (lane_index, lane) in lanes.iter_mut().enumerate() {
                    let lane_key = json!([key, lane["lane"]]);
                    replace(
                        &mut lane["id"],
                        seed,
                        &world,
                        "lane",
                        &lane_key,
                        &format!("body.paths.segments[{index}].lanes[{lane_index}].id"),
                    )?;
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_reference_ids() -> Result<(), String> {
        assert_eq!(
            entity_id(42, "peninsula", "vehicle", &json!(5))?,
            "vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088"
        );
        assert_eq!(
            entity_id(42, "east_crossing", "segment", &json!("approach"))?,
            "segment_a0d600b0-baeb-49cf-96fa-a5bd354fc966"
        );
        assert_eq!(
            entity_id(42, "east_crossing", "lane", &json!(["approach", 1]))?,
            "lane_ef09391e-b2e8-4b0a-9138-795ea11f906f"
        );
        assert_eq!(
            entity_id(-7, "世界", "road-segment", &json!(["café", -2]))?,
            "road_segment_4df8e271-5e99-4a3c-80e1-d1810c96f005"
        );
        assert_eq!(
            entity_id(42, "world", "fork", &json!(1))?,
            "decision_dffb35c8-986d-4e0f-b3d5-1c01d9e1daf5"
        );
        Ok(())
    }

    #[test]
    fn rejects_invalid_keys() {
        for key in [
            json!(null),
            json!(true),
            json!(1.5),
            json!(""),
            json!([]),
            json!([[1]]),
        ] {
            assert!(entity_id(42, "world", "vehicle", &key).is_err());
        }
        assert!(entity_id(42, "world", "!!!", &json!(1)).is_err());
        assert!(entity_id(42, "world", "run", &json!(1)).is_err());
    }

    #[test]
    fn all_fixture_identities_and_mismatch_detection() -> Result<(), String> {
        for source in [
            include_str!("../../../prototypes/milestones/fixtures/v1/queue.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/diversion.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/lane_choice.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/merge.json"),
        ] {
            let mut document: Value =
                serde_json::from_str(source).map_err(|error| error.to_string())?;
            let original = document.clone();
            regenerate(&mut document)?;
            assert_eq!(document, original);
            let path = if document["case"] == "diversion" {
                "/body/creation/requests/0/id"
            } else {
                "/body/inputs/requests/0/id"
            };
            *document.pointer_mut(path).ok_or("Missing test identity")? = json!("vehicle_wrong");
            assert!(
                regenerate(&mut document).is_err_and(|error| error.contains("Identity mismatch"))
            );
        }
        Ok(())
    }
}
