//! Bounded CLI checks for the Bay Bridge trip exchange.
#![forbid(unsafe_code)]

use serde_json::{Value, json};
use std::fs;
use std::io::{BufRead, BufReader};
use std::process::{Command, Stdio};
use uuid::Uuid;

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;
const BRIDGE: &[u8] =
    include_bytes!("../../../prototypes/milestones/fixtures/vehicle-trip/bridge-v1.json");

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_traffic-case"))
}

fn first(args: &[&str]) -> TestResult<Value> {
    let mut child = cli()
        .args(args)
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    // Close the pipe after the first record so generation stops early.
    let mut line = Vec::new();
    let read =
        BufReader::new(child.stdout.take().ok_or("Missing pipe")?).read_until(b'\n', &mut line);
    child.wait()?;
    read?;
    assert!(line.ends_with(b"\n"));
    Ok(traffic_case::input::parse(&line)?)
}

#[test]
fn only_the_committed_view_includes_the_original_identities() -> TestResult {
    let case = traffic_case::input::parse(BRIDGE)?;
    let mut plan = case["proposal"].clone();
    plan["trip"]["vehicle_id"] = Value::Null;
    plan["trip"]["traveler_ids"] = json!([]);
    for workers in ["1", "2"] {
        assert_eq!(first(&["--trip-plan", workers])?, plan);
        assert_eq!(
            first(&["--committed-trips", workers, "--seed", "42"])?,
            case["proposal"]
        );
    }
    let other = first(&["--committed-trips", "1", "--seed", "-7"])?;
    assert_ne!(
        other["trip"]["vehicle_id"],
        case["proposal"]["trip"]["vehicle_id"]
    );
    Ok(())
}

#[test]
fn malformed_options_produce_no_records() -> TestResult {
    for args in [
        &["--trip-plan"][..],
        &["--trip-plan", "3"],
        &["--trip-plan", "1", "--seed", "x"],
        &["--committed-trips", "2", "--seed", "42", "extra"],
        &["--committed-trips", "1", "--seed", "9007199254740992"],
        &["--full-day-plan", "input", "output", "extra"],
    ] {
        let run = cli().args(args).output()?;
        assert!(!run.status.success(), "{args:?}");
        assert!(run.stdout.is_empty());
    }
    Ok(())
}

#[test]
fn invalid_or_incomplete_plans_never_create_output() -> TestResult {
    let root = std::env::temp_dir().join(format!("traffic plan {}", Uuid::now_v7()));
    fs::create_dir(&root)?;
    let file = root.join("plan.jsonl");
    let dir = root.join("results");
    let plan = first(&["--trip-plan", "1"])?;
    let committed = traffic_case::input::parse(BRIDGE)?["proposal"].clone();
    let duplicate = plan.to_string().replacen('{', r#"{"version":1,"#, 1);
    for bad in [
        duplicate.as_bytes(),
        b"\xff",
        b"\n",
        b"{}",
        &vec![b' '; traffic_case::input::LIMIT + 1],
    ] {
        let mut bytes = format!("{plan}\n").into_bytes();
        bytes.extend_from_slice(bad);
        fs::write(&file, bytes)?;
        let run = cli().arg("--full-day-plan").arg(&file).arg(&dir).output()?;
        assert!(!run.status.success());
        let error = String::from_utf8(run.stderr)?;
        assert!(error.contains("Trip plan line 2"), "{error}");
        assert!(run.stdout.is_empty());
        assert!(!dir.exists());
    }
    for rows in [
        String::new(),
        format!("{plan}\n{plan}\n"),
        committed.to_string(),
    ] {
        fs::write(&file, &rows)?;
        let run = cli().arg("--full-day-plan").arg(&file).arg(&dir).output()?;
        assert!(!run.status.success());
        assert!(run.stdout.is_empty());
        assert!(!dir.exists());
        assert_eq!(fs::read_to_string(&file)?, rows);
    }
    let existing = cli()
        .arg("--full-day-plan")
        .arg(&file)
        .arg(&root)
        .output()?;
    assert!(!existing.status.success());
    assert!(String::from_utf8(existing.stderr)?.contains("already exists"));
    assert_eq!(fs::read_to_string(&file)?, committed.to_string());
    fs::remove_file(file)?;
    fs::remove_dir(root)?;
    Ok(())
}
