//! Bounded, byte-exact comparison of native canonical turn streams.
use serde_core::Deserializer;
use serde_json::{Value, json};
use std::path::Path;
use std::time::{Duration, Instant};

/// Diagnostic wall intervals only. Never included in a turn.
#[derive(Default)]
pub struct Timing {
    pub equality: Duration,
    pub validation: Duration,
}

const MAX_RECORD: usize = 256 * 1024;
const MAX_ROWS: usize = 4096 * 480;

// Long replay records two directions. The handoff uses one approach.
const VEHICLE_PATHS: [&str; 3] = [
    "/state/sample/east/vehicles",
    "/state/sample/west/vehicles",
    "/state/sample/vehicles",
];

/// Compare trusted native-generated turns, retaining the first different pair.
/// The caller owns the existing evidence directory; files are never overwritten.
pub fn compare(
    left: impl Iterator<Item = Result<Vec<u8>, String>>,
    right: impl Iterator<Item = Result<Vec<u8>, String>>,
    expected: usize,
    directory: &Path,
) -> Result<Value, String> {
    timed(left, right, expected, directory, &mut Timing::default())
}

/// Include the actual byte check and header validation as separate measurements.
pub fn timed(
    mut left: impl Iterator<Item = Result<Vec<u8>, String>>,
    mut right: impl Iterator<Item = Result<Vec<u8>, String>>,
    expected: usize,
    directory: &Path,
    timing: &mut Timing,
) -> Result<Value, String> {
    if !(1..=MAX_ROWS).contains(&expected) || !directory.is_dir() {
        return Err(
            "Expected a bounded positive turn count and existing evidence directory".into(),
        );
    }
    let mut bytes = 0_u64;
    for index in 0..=expected {
        let a = left.next().transpose()?;
        let b = right.next().transpose()?;
        if a.is_none() && b.is_none() {
            if index != expected {
                return Err(format!("Both streams ended early at record {}", index + 1));
            }
            return Ok(
                json!({"passed":true,"matched":index,"total":expected,"bytes":bytes,"first":null}),
            );
        }
        let start = Instant::now();
        let equal = std::hint::black_box(&a) == std::hint::black_box(&b);
        timing.equality += start.elapsed();
        if equal
            && index < expected
            && let Some(record) = &a
        {
            let start = Instant::now();
            validate(record, index)?;
            timing.validation += start.elapsed();
            bytes += u64::try_from(record.len()).map_err(|e| e.to_string())?;
            continue;
        }
        if equal {
            return Err("Both streams contain more than the expected turn count".into());
        }
        let a = a.unwrap_or_default();
        let b = b.unwrap_or_default();
        if a.len() > MAX_RECORD || b.len() > MAX_RECORD {
            return Err("Turn exceeds the bounded record size".into());
        }
        let av = serde_json::from_slice::<Value>(&a).ok();
        let bv = serde_json::from_slice::<Value>(&b).ok();
        let (field, old, new) = match (&av, &bv) {
            (Some(old), Some(new)) => difference(old, new, "")
                .unwrap_or_else(|| ("bytes".into(), Value::Null, Value::Null)),
            _ => (
                "record".into(),
                json!(if a.is_empty() { "EOF" } else { "invalid JSON" }),
                json!(if b.is_empty() { "EOF" } else { "invalid JSON" }),
            ),
        };
        let ids = changed_ids(av.as_ref(), bv.as_ref());
        let offset = a
            .iter()
            .zip(&b)
            .position(|(x, y)| x != y)
            .unwrap_or(a.len().min(b.len()));
        let mut report = json!({"passed":false,"matched":index,"total":expected,"bytes":bytes,
            "first":{"record":index+1,"tick":index,"substep":index%12,"field":field,
                "expected":old,"actual":new,"vehicle_ids":ids,"byte_in_record":offset}});
        if let (Some(old), Some(new)) = (&av, &bv) {
            for path in VEHICLE_PATHS {
                if let Some((field, old, new)) = difference(
                    &old.pointer(path).cloned().unwrap_or(Value::Null),
                    &new.pointer(path).cloned().unwrap_or(Value::Null),
                    &path[1..].replace('/', "."),
                ) {
                    report["first"]["vehicle_field"] = json!(field);
                    report["first"]["vehicle_expected"] = old;
                    report["first"]["vehicle_actual"] = new;
                    break;
                }
            }
        }
        let folder = directory.join(format!("difference_{}", uuid::Uuid::now_v7()));
        std::fs::create_dir(&folder).map_err(|e| format!("Create evidence directory: {e}"))?;
        report["first"]["evidence"] = json!(folder.to_string_lossy());
        write_new(&folder.join("expected.jsonl"), &a)?;
        write_new(&folder.join("actual.jsonl"), &b)?;
        write_new(
            &folder.join("summary.json"),
            &serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )?;
        return Ok(report);
    }
    Err("Turn count validation failed".into())
}

fn validate(record: &[u8], index: usize) -> Result<(), String> {
    if record.len() > MAX_RECORD
        || record.last() != Some(&b'\n')
        || record[..record.len().saturating_sub(1)].contains(&b'\n')
    {
        return Err("Invalid bounded LF turn framing".into());
    }
    let mut parser = serde_json::Deserializer::from_slice(record);
    parser
        .deserialize_map(Header(index))
        .map_err(|e| format!("Invalid turn JSON: {e}"))?;
    parser
        .end()
        .map_err(|e| format!("Invalid turn JSON suffix: {e}"))
}

struct Header(usize);
impl<'de> serde_core::de::Visitor<'de> for Header {
    type Value = ();
    fn expecting(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("a canonical v2 turn object")
    }
    fn visit_map<A: serde_core::de::MapAccess<'de>>(self, mut map: A) -> Result<(), A::Error> {
        let mut fields = 0_u8;
        while let Some(key) = map.next_key::<&str>()? {
            let bit = match key {
                "schema" => {
                    if map.next_value::<&str>()? != "citiesspire.turn.v2" {
                        return Err(serde_core::de::Error::custom("Invalid v2 schema"));
                    }
                    1
                }
                "tick" | "substep" => {
                    let expected = if key == "tick" { self.0 } else { self.0 % 12 };
                    if map.next_value::<usize>()? != expected {
                        return Err(serde_core::de::Error::custom("Invalid turn position"));
                    }
                    if key == "tick" { 2 } else { 4 }
                }
                _ => {
                    map.next_value::<serde_core::de::IgnoredAny>()?;
                    0
                }
            };
            if bit != 0 && fields & bit != 0 {
                return Err(serde_core::de::Error::custom("Duplicate turn header"));
            }
            fields |= bit;
        }
        if fields != 7 {
            return Err(serde_core::de::Error::custom("Incomplete v2 turn header"));
        }
        Ok(())
    }
}

fn write_new(path: &Path, bytes: &[u8]) -> Result<(), String> {
    use std::io::Write;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|e| format!("Create evidence file: {e}"))?;
    file.write_all(bytes)
        .map_err(|e| format!("Write evidence file: {e}"))
}

fn difference(a: &Value, b: &Value, path: &str) -> Option<(String, Value, Value)> {
    if a == b {
        return None;
    }
    match (a, b) {
        (Value::Object(x), Value::Object(y)) => {
            for key in x.keys().chain(y.keys().filter(|key| !x.contains_key(*key))) {
                let next = if path.is_empty() {
                    key.clone()
                } else {
                    format!("{path}.{key}")
                };
                if let Some(found) = difference(&a[key], &b[key], &next) {
                    return Some(found);
                }
            }
        }
        (Value::Array(x), Value::Array(y)) => {
            for index in 0..x.len().max(y.len()) {
                if let Some(found) = difference(
                    x.get(index).unwrap_or(&Value::Null),
                    y.get(index).unwrap_or(&Value::Null),
                    &format!("{path}[{index}]"),
                ) {
                    return Some(found);
                }
            }
        }
        _ => {}
    }
    Some((path.into(), a.clone(), b.clone()))
}

fn changed_ids(a: Option<&Value>, b: Option<&Value>) -> Vec<Value> {
    let mut ids = Vec::new();
    for pointer in VEHICLE_PATHS {
        let x = a
            .and_then(|v| v.pointer(pointer))
            .and_then(Value::as_array)
            .map_or(&[][..], Vec::as_slice);
        let y = b
            .and_then(|v| v.pointer(pointer))
            .and_then(Value::as_array)
            .map_or(&[][..], Vec::as_slice);
        for (current, other) in [(x, y), (y, x)] {
            for vehicle in current {
                let id = &vehicle["id"];
                if !id.is_null()
                    && !other.iter().any(|v| v["id"] == *id && v == vehicle)
                    && !ids.contains(id)
                {
                    ids.push(id.clone());
                }
            }
        }
    }
    ids
}

#[cfg(test)]
mod tests {
    use super::*;
    const TURN: &str = "{\"schema\":\"citiesspire.turn.v2\",\"tick\":0,\"substep\":0}\n";
    #[test]
    fn busy_approach_reports_id_for_a_lost_reservation() {
        let a = json!({"state":{"sample":{"vehicles":[{"id":"vehicle_a","lanes":[1,2]}]}}});
        let b = json!({"state":{"sample":{"vehicles":[{"id":"vehicle_a","lanes":[2]}]}}});
        assert_eq!(changed_ids(Some(&a), Some(&b)), vec![json!("vehicle_a")]);
    }

    fn directory() -> std::path::PathBuf {
        let path = std::env::temp_dir().join(format!("traffic_compare_{}", uuid::Uuid::now_v7()));
        assert!(std::fs::create_dir(&path).is_ok());
        path
    }
    fn rows(values: &[&str]) -> impl Iterator<Item = Result<Vec<u8>, String>> {
        values.iter().map(|v| Ok(v.as_bytes().to_vec()))
    }
    #[test]
    fn retains_first_pair_without_clobbering() -> Result<(), String> {
        let dir = directory();
        let a = [TURN, "{\"tick\":1}\n"];
        let b = [a[0], "{\"tick\":2}\n"];
        let one = compare(rows(&a), rows(&b), 2, &dir)?;
        let two = compare(rows(&a), rows(&b), 2, &dir)?;
        assert_eq!(one["matched"], 1);
        assert_eq!(one["bytes"], a[0].len());
        assert_ne!(one["first"]["evidence"], two["first"]["evidence"]);
        let path = Path::new(one["first"]["evidence"].as_str().ok_or("Missing path")?);
        assert_eq!(
            std::fs::read(path.join("expected.jsonl")).map_err(|e| e.to_string())?,
            a[1].as_bytes()
        );
        std::fs::remove_dir_all(dir).map_err(|e| e.to_string())
    }
    #[test]
    fn fails_closed_for_incomplete_malformed_and_extra() {
        let dir = directory();
        for rows_in in [
            &[][..],
            &["broken\n"][..],
            &["{}"][..],
            &["{}\n", "{}\n"][..],
        ] {
            assert!(compare(rows(rows_in), rows(rows_in), 1, &dir).is_err());
        }
        assert!(std::fs::remove_dir_all(dir).is_ok());
    }
    #[test]
    fn byte_only_and_eof_are_differences() -> Result<(), String> {
        let dir = directory();
        let report = compare(rows(&["{}\n"]), rows(&["{ }\n"]), 1, &dir)?;
        assert_eq!(report["first"]["field"], "bytes");
        let report = compare(rows(&["{}\n"]), rows(&[]), 1, &dir)?;
        assert_eq!(report["first"]["actual"], "EOF");
        assert_eq!(
            compare(rows(&[TURN]), rows(&[TURN]), 1, &dir)?["passed"],
            true
        );
        std::fs::remove_dir_all(dir).map_err(|e| e.to_string())
    }
    #[test]
    fn reports_both_changed_vehicle_ids_and_attribute() -> Result<(), String> {
        let dir = directory();
        let a = "{\"gate_open\":true,\"state\":{\"sample\":{\"east\":{\"vehicles\":[{\"id\":\"vehicle_a\",\"slot\":0}]},\"west\":{\"vehicles\":[{\"id\":\"vehicle_b\",\"slot\":1}]}}}}\n";
        let b = a
            .replace("true", "false")
            .replace("\"slot\":0", "\"slot\":2")
            .replace("\"slot\":1", "\"slot\":3");
        let report = compare(rows(&[a]), rows(&[&b]), 1, &dir)?;
        assert_eq!(
            report["first"]["vehicle_ids"],
            json!(["vehicle_a", "vehicle_b"])
        );
        assert_eq!(report["first"]["field"], "gate_open");
        assert_eq!(
            report["first"]["vehicle_field"],
            "state.sample.east.vehicles[0].slot"
        );
        std::fs::remove_dir_all(dir).map_err(|e| e.to_string())
    }
}
