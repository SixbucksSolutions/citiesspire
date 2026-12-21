//! Compare storage policies on fresh runs of the very same native commute.
//! No reference, host timing or writer state drives simulation decisions.
mod record;
use super::{
    HELP,
    commute::{HELD, LAST},
    emit,
};
pub(super) use record::capture;
use record::{DELAY_MS, FAIL_AT, MAX_BYTES, MAX_LINES, STRIDE};
use serde_json::{Value, json};
use std::ffi::{OsStr, OsString};
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;
use traffic_case::stream_compare::{compare, lines};

const MODES: [&str; 5] = ["sync", "queued", "sync_slow", "slow", "failed"];

fn workers(n: &OsStr) -> Result<usize, String> {
    match n.to_str() {
        Some("1") => Ok(1),
        Some("2") => Ok(2),
        _ => Err(HELP.into()),
    }
}

fn trial(mode: &str, n: usize, dest: &Path) -> Result<Value, String> {
    if !MODES.contains(&mode) {
        return Err(HELP.into());
    }
    let file = File::create_new(dest).map_err(|e| format!("Cannot create new trace: {e}"))?;
    let run = capture(n, None, false, Some(file), mode, true)?;
    Ok(run.metrics)
}

fn same_traffic(baseline: &Value, run: &Value) -> bool {
    let (Some(a), Some(b)) = (baseline["samples"].as_array(), run["samples"].as_array()) else {
        return false;
    };
    a.len() == LAST + 1
        && b.len() == a.len()
        && a.iter().zip(b).all(|(x, y)| x[7] == y[7] && x[8] == y[8])
        && run["generated_sha256"] == HELD
        && run["completed"] == 26
}

fn check(n: usize, dir: &Path) -> Result<(), String> {
    fs::create_dir(dir).map_err(|e| format!("Create new trace directory: {e}"))?;
    let baseline = capture(n, None, false, None, "off", true)?.metrics;
    let mut runs = json!({});
    let mut checks = json!({});
    let reference = dir.join("sync.jsonl");
    let mut passed = baseline["completed"] == 26;
    for mode in MODES {
        let path = dir.join(format!("{mode}.jsonl"));
        let run = trial(mode, n, &path)?;
        let expected = if mode == "failed" { FAIL_AT } else { LAST + 1 };
        let status = if mode == "failed" {
            run["error"] == "write" && run["complete"] == false
        } else {
            run["error"].is_null() && run["complete"] == true
        };
        let same = same_traffic(&baseline, &run);
        // Never compare a truncated reference against itself. Keep the
        // storage error and completed simulation counts in the report.
        if !status || run["written"] != expected {
            passed = false;
            checks[mode] = json!({"traffic":same,"file":null});
            runs[mode] = run;
            break;
        }
        let proof = compare(
            lines(&reference)?.take(expected),
            lines(&path)?,
            expected,
            dir,
        )?;
        passed &= same && run["written_bytes"] == proof["bytes"] && proof["passed"] == true;
        checks[mode] = json!({"traffic":same,"file":proof});
        runs[mode] = run;
        if !passed {
            break;
        }
    }
    let report = json!({"schema":"citiesspire.trace-study.v1","workers":n,"passed":passed,
   "os":std::env::consts::OS,"arch":std::env::consts::ARCH,"release":!cfg!(debug_assertions),
   "max_lines":MAX_LINES,"max_bytes":MAX_BYTES,"fail_at":FAIL_AT,"delay_ms":DELAY_MS,"stride":STRIDE,
   "baseline":baseline,"runs":runs,"checks":checks});
    // A full filesystem can reject the report too. Preserve failed metrics
    // on stdout when the trace itself was incomplete.
    if !passed {
        emit(&mut io::stdout().lock(), &report)?;
    }
    let mut out =
        BufWriter::new(File::create_new(dir.join("summary.json")).map_err(|e| e.to_string())?);
    emit(&mut out, &report)?;
    out.flush().map_err(|e| e.to_string())?;
    if !passed {
        return Err("Trace check failed. Inspect summary.json.".into());
    }
    emit(&mut io::stdout().lock(), &report)
}

pub(super) fn execute(args: &[OsString]) -> Result<(), String> {
    match args {
        [flag, n, path] if flag == "--trace-check" => check(workers(n)?, Path::new(path)),
        [flag, mode, n, path] if flag == "--trace-run" => {
            let run = trial(mode.to_str().ok_or(HELP)?, workers(n)?, Path::new(path))?;
            emit(&mut io::stdout().lock(), &run)?;
            if run["complete"] != true {
                return Err(format!("Incomplete recording: {}", run["error"]));
            }
            if run["generated_sha256"] != HELD {
                return Err("Unexpected generated traffic".into());
            }
            Ok(())
        }
        _ => Err(HELP.into()),
    }
}
