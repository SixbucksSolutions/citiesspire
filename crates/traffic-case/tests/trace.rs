//! Check native trace artifacts against a separate held-corridor process.
#![forbid(unsafe_code)]

use serde_json::Value;
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::process::Command;
use traffic_case::stream_compare::lines;
use uuid::Uuid;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_traffic-case"))
}

fn workspace() -> Result<PathBuf> {
    let root = std::env::temp_dir().join(format!("traffic trace {}", Uuid::now_v7()));
    fs::create_dir(&root)?;
    Ok(root)
}

fn check_samples(run: &Value) -> Result<()> {
    let samples = run["samples"].as_array().ok_or("Missing samples")?;
    assert_eq!(samples.len(), 1135);
    let mut totals = [0_u64; 3];
    let mut peaks = [0_u64; 2];
    for sample in samples {
        assert_eq!(sample.as_array().ok_or("Missing step metrics")?.len(), 9);
        for (index, total) in totals.iter_mut().enumerate() {
            *total += sample[index].as_u64().ok_or("Missing step time")?;
        }
        for (index, peak) in peaks.iter_mut().enumerate() {
            *peak = (*peak).max(sample[index + 3].as_u64().ok_or("Missing pending work")?);
        }
    }
    for (key, total) in ["native_ns", "encode_ns", "enqueue_ns"]
        .into_iter()
        .zip(totals)
    {
        assert_eq!(run[key], total, "{key}");
    }
    assert_eq!(run["peak_lines"], peaks[0]);
    assert_eq!(run["peak_bytes"], peaks[1]);
    let native = run["tick_ns"].as_array().ok_or("Missing native ticks")?;
    let producer = run["producer_tick_ns"]
        .as_array()
        .ok_or("Missing producer ticks")?;
    assert_eq!((native.len(), producer.len()), (95, 95));
    let mut wall = 0;
    for (i, group) in samples.chunks(12).enumerate() {
        let elapsed = group.iter().filter_map(|row| row[0].as_u64()).sum::<u64>();
        assert_eq!(native[i], elapsed);
        let lap = producer[i].as_u64().ok_or("Invalid lap")?;
        assert!(lap >= elapsed);
        wall += lap;
    }
    assert!(wall <= run["loop_ns"].as_u64().ok_or("Invalid loop")?);
    assert_eq!(samples.last().ok_or("Missing last step")?[8], 26);
    Ok(())
}

fn check_run(mode: &str, run: &Value, path: &Path, reference: &Path) -> Result<()> {
    let failed = mode == "failed";
    let written = if failed { 419 } else { 1135 };
    assert_eq!(run["steps"], 1135);
    assert_eq!(run["completed"], 26);
    assert_eq!(run["generated_bytes"], 5_669_878);
    assert_eq!(run["complete"], !failed);
    let error = run.get("error").ok_or("Missing trace status")?;
    let accepted = run["accepted"].as_u64().ok_or("Missing accepted count")?;
    if failed {
        assert_eq!(error, "write");
        // The producer may outrun the writer before it observes the failure.
        assert!((written + 1..=1135).contains(&accepted));
    } else {
        assert!(error.is_null());
        assert_eq!(accepted, 1135);
    }
    assert_eq!(run["written"], written);
    assert_eq!(run["written_bytes"], fs::metadata(path)?.len());
    let mut actual = lines(path)?;
    let mut expected = lines(reference)?;
    for tick in 0..written {
        let row = actual.next().ok_or("Short recording")??;
        assert!(
            row == expected.next().ok_or("Short reference")??,
            "{mode} tick {tick}"
        );
    }
    assert!(actual.next().is_none(), "Extra bytes after {mode} trace");
    assert_eq!(expected.next().is_some(), failed);

    let number = |key: &str| {
        run[key]
            .as_u64()
            .ok_or_else(|| format!("{mode}: missing {key}"))
    };
    let total = number("total_ns")?;
    let simulation = number("loop_ns")?;
    assert!(simulation + number("drain_ns")? + number("flush_ns")? <= total);
    assert!(
        number("native_ns")? + number("encode_ns")? + number("enqueue_ns")? + number("audit_ns")?
            <= simulation
    );
    // Queued writes can overlap the simulation loop.
    assert!(number("write_ns")? + number("flush_ns")? <= total);
    check_samples(run)?;
    if matches!(mode, "sync" | "sync_slow") {
        for field in ["peak_lines", "peak_bytes", "enqueue_ns"] {
            assert_eq!(run[field], 0, "{mode} {field}");
        }
    } else {
        assert!((1..=accepted).contains(&number("peak_lines")?));
        assert!(number("peak_bytes")? > 0);
    }
    Ok(())
}

#[test]
fn traces_match_across_workers_and_a_failed_writer_leaves_only_the_prefix() -> Result<()> {
    let root = workspace()?;
    let reference = root.join("held.jsonl");
    assert!(
        cli()
            .args(["--corridor", "held", "1"])
            .stdout(File::create_new(&reference)?)
            .status()?
            .success()
    );
    let case = root.join("check");
    let check = cli().args(["--trace-check", "2"]).arg(&case).output()?;
    assert!(
        check.status.success(),
        "{}",
        String::from_utf8_lossy(&check.stderr)
    );
    assert!(check.stdout == fs::read(case.join("summary.json"))?);
    let report: Value = serde_json::from_slice(&check.stdout)?;
    assert_eq!(report["passed"], true);
    assert_eq!(report["workers"], 2);
    let baseline = &report["baseline"];
    check_samples(baseline)?;
    assert_eq!(baseline["generated_bytes"], 0);
    assert_eq!(baseline["written"], 0);
    for mode in ["sync", "queued", "sync_slow", "slow", "failed"] {
        check_run(
            mode,
            &report["runs"][mode],
            &case.join(format!("{mode}.jsonl")),
            &reference,
        )?;
    }

    // An expected fault passes the comparison above but fails an individual run.
    for mode in ["queued", "failed"] {
        let path = root.join(format!("{mode}.jsonl"));
        let child = cli().args(["--trace-run", mode, "1"]).arg(&path).output()?;
        assert_eq!(
            child.status.success(),
            mode != "failed",
            "{}",
            String::from_utf8_lossy(&child.stderr)
        );
        check_run(
            mode,
            &serde_json::from_slice(&child.stdout)?,
            &path,
            &reference,
        )?;
    }
    fs::remove_dir_all(root)?;
    Ok(())
}

#[test]
fn trace_commands_reject_bad_inputs_and_protect_existing_outputs() -> Result<()> {
    let root = workspace()?;
    let new = root.join("new");
    for args in [
        &["--trace-run", "unknown", "1"][..],
        &["--trace-run", "sync", "0"],
        &["--trace-run", "queued", "3"],
        &["--trace-check", "3"],
        &["--trace-check", "0"],
    ] {
        let output = cli().args(args).arg(&new).output()?;
        assert!(!output.status.success(), "{args:?}");
        assert!(!new.try_exists()?);
    }
    let existing = root.join("existing.jsonl");
    fs::write(&existing, b"keep\n")?;
    for mode in ["sync", "queued"] {
        let output = cli()
            .args(["--trace-run", mode, "1"])
            .arg(&existing)
            .output()?;
        assert!(!output.status.success());
        assert_eq!(fs::read(&existing)?, b"keep\n");
    }
    let check = cli().args(["--trace-check", "1"]).arg(&root).output()?;
    assert!(!check.status.success());
    assert_eq!(fs::read_dir(&root)?.count(), 1);
    assert_eq!(fs::read(existing)?, b"keep\n");
    fs::remove_dir_all(root)?;
    Ok(())
}
