//! Exercise the installed-style commands with no Python process or fixture arguments.
#![forbid(unsafe_code)]

use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use traffic_case::stream_compare::lines;
use uuid::Uuid;

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_traffic-case"))
}

fn workspace() -> PathBuf {
    std::env::temp_dir().join(format!("traffic restore {}", Uuid::now_v7()))
}

#[test]
fn fresh_process_replays_and_retains_the_first_changed_gate_turn()
-> Result<(), Box<dyn std::error::Error>> {
    let root = workspace();
    let run = cli().arg("--restore-check").arg(&root).output()?;
    assert!(
        run.status.success(),
        "Restore check failed in {}: {}",
        root.display(),
        String::from_utf8_lossy(&run.stderr)
    );
    let summary: Value = serde_json::from_slice(&run.stdout)?;
    assert_eq!(run.stdout, fs::read(root.join("summary.json"))?);
    assert_eq!(summary["passed"], true);
    assert_eq!(summary["after"], 418);
    assert_eq!(summary["first"], 419);
    assert_eq!(summary["end"], 1134);
    assert_eq!(summary["clean"]["matched"], 716);
    assert_eq!(summary["clean"]["total"], 716);
    assert_eq!(summary["delayed"]["matched"], 561);
    let first = &summary["delayed"]["first"];
    assert_eq!(first["tick"], 980);
    let evidence = Path::new(first["evidence"].as_str().ok_or("Missing evidence")?);
    let position = |name: &str, open: bool| -> Result<f64, Box<dyn std::error::Error>> {
        let record: Value = serde_json::from_slice(&fs::read(evidence.join(name))?)?;
        assert_eq!(record["tick"], 980);
        assert_eq!(record["state"]["sample"]["receiver"]["open"], open);
        let car = record["state"]["sample"]["vehicles"]
            .as_array()
            .and_then(|rows| rows.iter().find(|row| row["slot"] == 0))
            .ok_or("Missing gate leader")?;
        assert_eq!(car["id"], "vehicle_be32354d-0346-4552-abad-b4497353b775");
        Ok(car["x"].as_f64().ok_or("Missing leader position")?)
    };
    assert!(position("expected.jsonl", true)? > position("actual.jsonl", false)?);

    let checkpoint = root.join("checkpoint.json");
    let original = fs::read(&checkpoint)?;
    assert!(original.ends_with(b"\n"));
    assert!(!original.contains(&b'\r'));
    // Copy just the save to an unrelated working directory with no recordings.
    let isolated = workspace();
    fs::create_dir(&isolated)?;
    fs::write(isolated.join("copy.json"), &original)?;
    let replay = root.join("isolated.jsonl");
    let status = cli()
        .current_dir(&isolated)
        .args(["--resume-corridor", "copy.json"])
        .stdout(fs::File::create_new(&replay)?)
        .status()?;
    assert!(status.success());
    assert_eq!(fs::read(isolated.join("copy.json"))?, original);
    assert!(lines(&root.join("resumed.jsonl"))?.eq(lines(&replay)?));
    fs::remove_dir_all(isolated)?;

    assert!(
        !cli()
            .arg("--restore-check")
            .arg(&root)
            .output()?
            .status
            .success()
    );
    assert!(
        !cli()
            .args(["--save-corridor", "418"])
            .arg(&checkpoint)
            .output()?
            .status
            .success()
    );
    assert_eq!(fs::read(&checkpoint)?, original);
    assert_eq!(run.stdout, fs::read(root.join("summary.json"))?);

    for (name, passes) in [("resumed", true), ("delayed", false)] {
        let directory = root.join(name);
        let mut comparison = cli();
        comparison
            .arg("--compare-suffix")
            .arg(root.join("uninterrupted.jsonl"))
            .arg(root.join(format!("{name}.jsonl")))
            .args(["419", "1134"])
            .arg(&directory);
        let output = comparison.output()?;
        assert_eq!(output.status.success(), passes);
        let result: Value = serde_json::from_slice(&output.stdout)?;
        assert_eq!(result["passed"], passes);
        assert!(!comparison.output()?.status.success());
        assert_eq!(output.stdout, fs::read(directory.join("summary.json"))?);
    }
    fs::remove_dir_all(root)?;
    Ok(())
}

#[test]
fn invalid_saves_emit_no_partial_turns() -> Result<(), Box<dyn std::error::Error>> {
    let root = workspace();
    fs::create_dir(&root)?;
    let file = root.join("invalid.json");
    for data in [b"{}\n".to_vec(), vec![b' '; traffic_case::input::LIMIT + 1]] {
        fs::write(&file, &data)?;
        let output = cli().arg("--resume-corridor").arg(&file).output()?;
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert_eq!(fs::read(&file)?, data);
    }
    fs::remove_dir_all(root)?;
    Ok(())
}
