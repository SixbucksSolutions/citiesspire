//! Standalone replay of the #0076 demand. Diagnostics are never traffic inputs.
use super::{HELP, write_records, write_turns};
use serde_json::{Value, json};
use std::ffi::{OsStr, OsString};
use std::fs::{self, File};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::path::Path;
use traffic_case::{merge, stream_compare};

fn arguments(options: &[OsString]) -> Result<(i64, Option<&OsStr>), String> {
    let (seed, rest) = match options {
        [flag, n, rest @ ..] if flag == "--seed" => (
            n.to_str()
                .and_then(|s| s.parse::<i64>().ok())
                .ok_or("Invalid seed")?,
            rest,
        ),
        _ => (42, options),
    };
    match rest {
        [] => Ok((seed, None)),
        [flag, path] if flag == "--audit" => Ok((seed, Some(path))),
        _ => Err(HELP.into()),
    }
}

fn save(path: &Path, value: &Value) -> Result<(), String> {
    let mut file = BufWriter::new(File::create_new(path).map_err(|e| e.to_string())?);
    super::emit(&mut file, value)?;
    file.flush().map_err(|e| e.to_string())
}

pub(super) fn single(policy: &OsStr, options: &[OsString]) -> Result<(), String> {
    let (seed, file) = arguments(options)?;
    let (records, evidence) = merge::handoff(seed, policy.to_str().ok_or(HELP)?)?;
    if let Some(path) = file {
        save(Path::new(path), &evidence)?;
    }
    write_records(records)
}

fn lines(path: &Path) -> Result<impl Iterator<Item = Result<Vec<u8>, String>>, String> {
    let mut input = BufReader::new(File::open(path).map_err(|e| e.to_string())?);
    Ok(std::iter::from_fn(move || {
        let mut line = Vec::new();
        match input
            .by_ref()
            .take(256 * 1024 + 1)
            .read_until(b'\n', &mut line)
        {
            Ok(0) => None,
            Ok(_) => Some(Ok(line)),
            Err(e) => Some(Err(e.to_string())),
        }
    }))
}

fn summary(policy: &str, turns: &[Value], audit: &Value) -> Result<Value, String> {
    let ledger = &turns.last().ok_or("No turns")?["state"]["sample"];
    let trips = ledger["outcomes"].as_array().ok_or("Missing trip ledger")?;
    if trips.len() != 30
        || ledger["counts"]["completed"] != 30
        || ledger["counts"]["unfinished"] != 0
        || trips.iter().any(|t| t["status"] != "completed")
    {
        return Err("Incomplete busy merge".into());
    }
    let frames = audit["frames"].as_array().ok_or("Missing receipts")?;
    if frames.len() != turns.len() {
        return Err("Incomplete worker history".into());
    }
    let mut moved = Vec::new();
    let mut transfers = vec![0_usize; trips.len()];
    let mut claims = 0;
    for (step, frame) in frames.iter().enumerate() {
        let rows = frame["receipts"]
            .as_array()
            .ok_or("Missing step receipts")?;
        for row in rows {
            let slot = row["slot"]
                .as_u64()
                .and_then(|i| usize::try_from(i).ok())
                .ok_or("Invalid vehicle slot")?;
            if !row["owner"].is_null() {
                if row["lanes"].as_array().is_some_and(|a| a.len() == 2) {
                    claims += 1;
                }
                if row["owner"] != row["executor"] {
                    *transfers.get_mut(slot).ok_or("Unknown transfer")? += 1;
                    if step == 239 {
                        moved.push(slot);
                    }
                }
            }
        }
        if (238..=240).contains(&step) {
            for (slot, lanes) in [(0, json!([1, 2])), (3, json!([3, 2]))] {
                let r = rows
                    .iter()
                    .find(|r| r["slot"] == slot)
                    .ok_or("Missing transfer witness")?;
                let shifted = policy == "shifted";
                if r["lanes"] != lanes
                    || r["id"] != trips[slot]["id"]
                    || r["executor"] != usize::from(shifted && step > 239)
                    || r["owner"] != usize::from(shifted && step >= 239)
                {
                    return Err(format!(
                        "Lost reservation or ownership for {slot} at {step}"
                    ));
                }
            }
        }
    }
    moved.sort_unstable();
    let expected_moves = if policy == "shifted" { 9 } else { 0 };
    if moved.len() != expected_moves || transfers.iter().any(|n| *n != usize::from(policy != "one"))
    {
        return Err("Unexpected ownership transfer history".into());
    }
    Ok(
        json!({"workers":audit["workers"],"completed":trips.len(),"claims":claims,
              "transfers":transfers.iter().sum::<usize>(),"moved_at_239":moved,"metrics":audit["metrics"]}),
    )
}

pub(super) fn check(directory: &OsStr, options: &[OsString]) -> Result<(), String> {
    let (seed, None) = arguments(options)? else {
        return Err(HELP.into());
    };
    if seed.unsigned_abs() >= 1_u64 << 53 {
        return Err("Expected portable seed".into());
    }
    let root = Path::new(directory);
    fs::create_dir(root).map_err(|e| format!("Create new handoff directory: {e}"))?;
    let mut report =
        json!({"seed":seed,"scenario":"busy_merge","passed":true,"runs":{},"comparisons":{}});
    let mut count = 0;
    for policy in ["one", "fixed", "shifted"] {
        let (turns, audit) = merge::handoff(seed, policy)?;
        let file = root.join(format!("{policy}.jsonl"));
        let mut out = BufWriter::new(File::create_new(&file).map_err(|e| e.to_string())?);
        report["runs"][policy] = summary(policy, &turns, &audit)?;
        save(&root.join(format!("{policy}.audit.json")), &audit)?;
        if policy == "one" {
            count = turns.len();
        }
        write_turns(&mut out, turns)?;
        drop(out);
        if policy != "one" {
            let proof = stream_compare::compare(
                lines(&root.join("one.jsonl"))?,
                lines(&file)?,
                count,
                root,
            )?;
            if proof["passed"] != true {
                report["passed"] = json!(false);
            }
            report["comparisons"][policy] = proof;
        }
    }
    save(&root.join("summary.json"), &report)?;
    writeln!(io::stdout().lock(), "{report}").map_err(|e| e.to_string())?;
    if report["passed"] != true {
        return Err("Different native handoff turns".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn checks_native_case_and_rejects_lost_claim() -> Result<(), String> {
        let (records, mut audit) = merge::handoff(42, "shifted")?;
        let info = summary("shifted", &records, &audit)?;
        assert_eq!(info["moved_at_239"], json!([0, 1, 2, 3, 4, 5, 6, 11, 17]));
        assert_eq!(info["transfers"], 30);
        assert_eq!(info["claims"], 776);
        assert_eq!(info["metrics"]["count"], 63);
        assert_eq!(info["metrics"]["tail_steps"], 8);
        let car = audit["frames"][239]["receipts"]
            .as_array_mut()
            .and_then(|rows| rows.iter_mut().find(|r| r["slot"] == 0))
            .ok_or("Missing car 0")?;
        car["lanes"] = json!([2]);
        assert!(summary("shifted", &records, &audit).is_err());
        Ok(())
    }

    #[test]
    fn invalid_schedule_and_seed_fail_before_execution() {
        assert!(merge::handoff(42, "unknown").is_err());
        assert!(merge::handoff(i64::MIN, "one").is_err());
        assert!(arguments(&["--seed".into(), "bad".into()]).is_err());
        assert!(arguments(&["--unknown".into()]).is_err());
    }
}
