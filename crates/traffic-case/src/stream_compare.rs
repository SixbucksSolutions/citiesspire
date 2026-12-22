//! Bounded, byte-exact comparison of native canonical turn streams.
use crate::identity::DifferenceId;
use serde_core::Deserializer;
use serde_json::{Value, json};
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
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

// Long replay records directions separately. Handoff and corridor use one list.
const VEHICLE_PATHS: [&str; 3] = [
    "/state/sample/east/vehicles",
    "/state/sample/west/vehicles",
    "/state/sample/vehicles",
];

/// Read native turns verbatim, including the LF. Bound the read itself so a
/// missing line break cannot cause allocation of the rest of the recording.
pub fn lines(path: &Path) -> Result<impl Iterator<Item = Result<Vec<u8>, String>> + use<>, String> {
    let mut input = BufReader::new(File::open(path).map_err(|e| e.to_string())?);
    Ok(std::iter::from_fn(move || {
        let mut line = Vec::new();
        match input
            .by_ref()
            .take(MAX_RECORD as u64 + 1)
            .read_until(b'\n', &mut line)
        {
            Ok(0) => None,
            Ok(n) if n > MAX_RECORD => Some(Err("Turn exceeds the bounded record size".into())),
            Ok(_) => Some(Ok(line)),
            Err(e) => Some(Err(e.to_string())),
        }
    }))
}

/// Compare a restored recording against ticks `start..=end` of a full native
/// recording. Validate the skipped prefix but count only suffix records/bytes.
pub fn compare_suffix(
    reference: &Path,
    candidate: &Path,
    start: usize,
    end: usize,
    directory: &Path,
) -> Result<Value, String> {
    if start > end || end >= MAX_ROWS || !directory.is_dir() {
        return Err("Expected a bounded tick range and existing evidence directory".into());
    }
    let mut full = lines(reference)?;
    let suffix = lines(candidate)?;
    for tick in 0..start {
        let row = full.next().ok_or("Incomplete reference prefix")??;
        validate(&row, tick)?;
    }
    compare_range(
        full,
        suffix,
        start,
        end - start + 1,
        directory,
        &mut Timing::default(),
    )
}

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
    left: impl Iterator<Item = Result<Vec<u8>, String>>,
    right: impl Iterator<Item = Result<Vec<u8>, String>>,
    expected: usize,
    directory: &Path,
    timing: &mut Timing,
) -> Result<Value, String> {
    if !(1..=MAX_ROWS).contains(&expected) || !directory.is_dir() {
        return Err(
            "Expected a bounded positive turn count and existing evidence directory".into(),
        );
    }
    compare_range(left, right, 0, expected, directory, timing)
}

fn compare_range(
    mut left: impl Iterator<Item = Result<Vec<u8>, String>>,
    mut right: impl Iterator<Item = Result<Vec<u8>, String>>,
    first_tick: usize,
    expected: usize,
    directory: &Path,
    timing: &mut Timing,
) -> Result<Value, String> {
    let mut bytes = 0_u64;
    for index in 0..=expected {
        let tick = first_tick + index;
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
            validate(record, tick)?;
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
                record_status(&a, av.as_ref()),
                record_status(&b, bv.as_ref()),
            ),
        };
        let ids = changed_ids(av.as_ref(), bv.as_ref());
        let offset = a
            .iter()
            .zip(&b)
            .position(|(x, y)| x != y)
            .unwrap_or(a.len().min(b.len()));
        let mut report = json!({"passed":false,"matched":index,"total":expected,"bytes":bytes,
            "first":{"record":index+1,"tick":tick,"substep":tick%12,"field":field,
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
        let folder = directory.join(DifferenceId::now().to_string());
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

fn record_status(bytes: &[u8], parsed: Option<&Value>) -> Value {
    if bytes.is_empty() {
        json!("EOF")
    } else if parsed.is_some() {
        json!("present")
    } else {
        json!("invalid JSON")
    }
}

fn validate(record: &[u8], index: usize) -> Result<(), String> {
    if record.len() > MAX_RECORD
        || record.last() != Some(&b'\n')
        || record[..record.len().saturating_sub(1)].contains(&b'\n')
        || record.contains(&b'\r')
        || std::str::from_utf8(record).is_err()
    {
        return Err("Invalid bounded UTF-8 LF turn framing".into());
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

    fn turn(tick: usize) -> String {
        let row = json!({"schema":"citiesspire.turn.v2","tick":tick,"substep":tick%12,
            "state":{"sample":{"vehicles":[{"id":"vehicle_a","slot":0}]}}});
        format!("{row}\n")
    }

    #[test]
    fn suffix_counts_only_compared_rows_and_preserves_absolute_time()
    -> Result<(), Box<dyn std::error::Error>> {
        let dir = directory();
        let full = dir.join("full.jsonl");
        let suffix = dir.join("suffix.jsonl");
        let turns: Vec<_> = (0..=13).map(turn).collect();
        let resumed = turns[11..].concat();
        std::fs::write(&full, turns.concat())?;
        std::fs::write(&suffix, &resumed)?;
        let check = || compare_suffix(&full, &suffix, 11, 13, &dir);
        assert_eq!(
            check()?,
            json!({"passed":true,"matched":3,"total":3,"bytes":resumed.len(),"first":null})
        );

        let changed = turns[12].replace("\"slot\":0", "\"slot\":1");
        std::fs::write(&suffix, format!("{}{changed}broken\n", turns[11]))?;
        let result = check()?;
        assert_eq!(result["passed"], false);
        assert_eq!(result["matched"], 1);
        assert_eq!(result["total"], 3);
        assert_eq!(result["bytes"], turns[11].len());
        let first = &result["first"];
        assert_eq!(first["record"], 2);
        assert_eq!(first["tick"], 12);
        assert_eq!(first["substep"], 0);
        assert_eq!(first["field"], "state.sample.vehicles[0].slot");
        assert_eq!(first["vehicle_ids"], json!(["vehicle_a"]));
        assert_eq!(first["vehicle_field"], first["field"]);
        assert_eq!(first["expected"], 0);
        assert_eq!(first["actual"], 1);
        let saved = Path::new(first["evidence"].as_str().ok_or("Missing path")?);
        assert_eq!(
            std::fs::read(saved.join("expected.jsonl"))?,
            turns[12].as_bytes()
        );
        assert_eq!(
            std::fs::read(saved.join("actual.jsonl"))?,
            changed.as_bytes()
        );
        let summary: Value = serde_json::from_slice(&std::fs::read(saved.join("summary.json"))?)?;
        assert_eq!(summary, result);
        std::fs::remove_dir_all(dir)?;
        Ok(())
    }

    #[test]
    fn suffix_preserves_eof_and_partial_line_evidence() -> Result<(), Box<dyn std::error::Error>> {
        let dir = directory();
        let full = dir.join("full.jsonl");
        let suffix = dir.join("suffix.jsonl");
        std::fs::write(&full, [turn(0), turn(1)].concat())?;
        let check = || compare_suffix(&full, &suffix, 1, 1, &dir);
        std::fs::write(&suffix, "")?;
        let short = check()?;
        assert_eq!(short["first"]["actual"], "EOF");
        assert_eq!(short["first"]["expected"], "present");
        assert_eq!(short["first"]["tick"], 1);
        assert_eq!(short["matched"], 0);
        std::fs::write(&suffix, [turn(1), turn(2)].concat())?;
        let extra = check()?;
        assert_eq!(extra["first"]["expected"], "EOF");
        assert_eq!(extra["first"]["actual"], "present");
        assert_eq!(extra["first"]["record"], 2);
        assert_eq!(extra["first"]["tick"], 2);
        assert_eq!(extra["matched"], 1);
        assert_eq!(extra["passed"], false);
        std::fs::write(&suffix, turn(1).trim_end())?;
        let partial = check()?;
        assert_eq!(partial["first"]["field"], "bytes");
        assert_eq!(partial["first"]["byte_in_record"], turn(1).len() - 1);
        std::fs::write(&suffix, vec![b'x'; MAX_RECORD + 1])?;
        assert!(check().is_err());
        std::fs::remove_dir_all(dir)?;
        Ok(())
    }

    #[test]
    fn suffix_rejects_bad_ranges_prefixes_and_matching_invalid_turns()
    -> Result<(), Box<dyn std::error::Error>> {
        let dir = directory();
        let full = dir.join("full.jsonl");
        let suffix = dir.join("suffix.jsonl");
        let check = |start, end| compare_suffix(&full, &suffix, start, end, &dir);
        std::fs::write(&full, [turn(0), turn(1)].concat())?;
        std::fs::write(&suffix, turn(1))?;
        assert!(check(2, 1).is_err());
        assert!(check(1, usize::MAX).is_err());
        assert!(check(1, 2).is_err());
        assert!(compare_suffix(&full, &suffix, 1, 1, &full).is_err());
        for prefix in [
            turn(1),
            turn(0).replace("\"substep\":0", "\"substep\":1"),
            turn(0).replace("v2", "v1"),
            turn(0).replace('\n', "\r\n"),
            "x".repeat(MAX_RECORD + 1),
            "broken\n".into(),
        ] {
            std::fs::write(&full, prefix + &turn(1))?;
            assert!(check(1, 1).is_err());
        }
        std::fs::write(&full, "")?;
        assert!(check(1, 1).is_err());
        for bad in [turn(0), turn(1).trim_end().into(), turn(1) + &turn(2)] {
            std::fs::write(&full, turn(0) + &bad)?;
            std::fs::write(&suffix, &bad)?;
            assert!(check(1, 1).is_err());
        }
        std::fs::remove_dir_all(dir)?;
        Ok(())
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
