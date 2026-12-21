//! Run the standalone commute and independently check its artifacts and verifier.
#![forbid(unsafe_code)]

use serde_json::Value;
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use traffic_case::stream_compare::lines;
use uuid::Uuid;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_traffic-case"))
}

fn workspace() -> Result<PathBuf> {
    let root = std::env::temp_dir().join(format!("traffic commute {}", Uuid::now_v7()));
    fs::create_dir(&root)?;
    Ok(root)
}

fn summary(command: &mut Command, directory: &Path, passed: bool) -> Result<Value> {
    let output = command.output()?;
    assert_eq!(
        output.status.success(),
        passed,
        "{command:?}: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(output.stdout, fs::read(directory.join("summary.json"))?);
    let report: Value = serde_json::from_slice(&output.stdout)?;
    assert_eq!(report["passed"], passed);
    Ok(report)
}

fn check_runs(report: &Value) -> Result<()> {
    assert_eq!(report["operation"], "run");
    assert_eq!(report["host"]["os"], std::env::consts::OS);
    assert_eq!(report["host"]["arch"], std::env::consts::ARCH);
    let mut runs = Vec::new();
    for run in report["runs"].as_array().ok_or("Missing runs")? {
        assert!(run["native_ns"].is_u64());
        assert!(run["output_ns"].is_u64());
        assert!(run["process_ns"].is_u64());
        assert!(
            run.get("peak_kib")
                .is_some_and(|v| v.is_null() || v.is_u64())
        );
        runs.push((
            run["workers"].as_u64().ok_or("Missing worker count")?,
            run["steps"].as_u64().ok_or("Missing step count")?,
        ));
    }
    runs.sort_unstable();
    assert_eq!(
        runs,
        [(1, 419), (1, 716), (1, 1135), (2, 419), (2, 716), (2, 1135)]
    );
    for (key, steps) in [
        ("pair", 1135),
        ("prefix_1", 419),
        ("prefix_2", 419),
        ("tail_1", 716),
        ("tail_2", 716),
    ] {
        let check = &report["checks"][key];
        assert_eq!(check["passed"], true, "{key}");
        assert_eq!(check["matched"], steps, "{key}");
        assert_eq!(check["total"], steps, "{key}");
        assert!(check["first"].is_null());
    }
    Ok(())
}

fn check_recordings(root: &Path, case: &Path) -> Result<()> {
    let reference = root.join("held.jsonl");
    assert!(
        cli()
            .args(["--corridor", "held", "1"])
            .stdout(File::create_new(&reference)?)
            .status()?
            .success()
    );
    let save = fs::read(case.join("save-1.json"))?;
    assert_eq!(save, fs::read(case.join("save-2.json"))?);
    assert_eq!(
        serde_json::from_slice::<Value>(&save)?["state"]["after"],
        418
    );
    for (worker, full) in [(1, "one.jsonl"), (2, "two.jsonl")] {
        let mut turns = lines(&case.join(full))?;
        let mut prefix = lines(&case.join(format!("prefix-{worker}.jsonl")))?;
        let mut tail = lines(&case.join(format!("tail-{worker}.jsonl")))?;
        let mut expected = lines(&reference)?;
        for tick in 0..=1134 {
            let row = expected.next().ok_or("Short reference")??;
            let part = if tick <= 418 { &mut prefix } else { &mut tail };
            assert!(
                turns.next().ok_or("Short run")?? == row,
                "{full} step {tick}"
            );
            assert!(
                part.next().ok_or("Short segment")?? == row,
                "worker {worker} step {tick}"
            );
        }
        assert!(expected.next().is_none() && turns.next().is_none());
        assert!(prefix.next().is_none() && tail.next().is_none());
    }
    Ok(())
}

fn check_damage(case: &Path, result: &Path) -> Result<()> {
    let tail = case.join("tail-1.jsonl");
    let expected = lines(&tail)?.next().ok_or("Missing 419")??;
    let mut corrupted = expected.clone();
    corrupted[0] = b'!';
    File::options()
        .write(true)
        .open(&tail)?
        .write_all(&corrupted)?;
    let failed = summary(
        cli().arg("--commute-verify").arg(case).arg(result),
        result,
        false,
    )?;
    let first = &failed["checks"]["tail_1"]["first"];
    assert_eq!(first["tick"], 419);
    assert_eq!(first["actual"], "invalid JSON");
    let evidence = Path::new(first["evidence"].as_str().ok_or("Missing evidence")?);
    assert_eq!(fs::read(evidence.join("actual.jsonl"))?, corrupted);
    File::options()
        .write(true)
        .open(&tail)?
        .write_all(&expected)?;
    Ok(())
}

fn check_shifted_tail(case: &Path, result: &Path) -> Result<()> {
    // Keep 419 and drop 420. The verifier must retain the first displaced pair,
    // even though every remaining record differs and the file ends early.
    let tail = case.join("tail-2.jsonl");
    let original = case.join("original.jsonl");
    fs::rename(&tail, &original)?;
    let mut rows = lines(&original)?;
    let mut out = BufWriter::new(File::create_new(&tail)?);
    out.write_all(&rows.next().ok_or("Missing 419")??)?;
    let expected = rows.next().ok_or("Missing 420")??;
    let actual = rows.next().ok_or("Missing 421")??;
    out.write_all(&actual)?;
    for row in rows {
        out.write_all(&row?)?;
    }
    out.flush()?;
    drop(out);
    let mut verify = cli();
    verify.arg("--commute-verify").arg(case).arg(result);
    let failed = summary(&mut verify, result, false)?;
    let comparison = &failed["checks"]["tail_2"];
    assert_eq!(comparison["matched"], 1);
    let first = &comparison["first"];
    assert_eq!(first["tick"], 420);
    let evidence = Path::new(first["evidence"].as_str().ok_or("Missing evidence")?);
    assert!(evidence.starts_with(result));
    assert!(!verify.output()?.status.success());
    assert_eq!(fs::read(evidence.join("expected.jsonl"))?, expected);
    assert_eq!(fs::read(evidence.join("actual.jsonl"))?, actual);
    fs::copy(original, tail)?;
    Ok(())
}

#[test]
fn worker_runs_and_restores_match_the_corridor_and_detect_a_shift() -> Result<()> {
    let root = workspace()?;
    let case = root.join("case");
    let mut check = cli();
    check.arg("--commute-check").arg(&case);
    let report = summary(&mut check, &case, true)?;
    check_runs(&report)?;
    check_recordings(&root, &case)?;
    assert!(!check.output()?.status.success());
    let clean = root.join("clean");
    let verified = summary(
        cli().arg("--commute-verify").arg(&case).arg(&clean),
        &clean,
        true,
    )?;
    assert_eq!(verified["operation"], "verify");
    assert!(verified["runs"].as_array().is_some_and(Vec::is_empty));
    assert_eq!(verified["checks"], report["checks"]);
    check_damage(&case, &root.join("damage"))?;
    check_shifted_tail(&case, &root.join("shifted"))?;
    let save = case.join("save-1.json");
    fs::write(&save, b"{}\n")?;
    let invalid = cli()
        .arg("--commute-verify")
        .arg(&case)
        .arg(root.join("bad-checkpoint"))
        .output()?;
    assert!(!invalid.status.success());
    assert!(String::from_utf8_lossy(&invalid.stderr).contains("Checkpoint"));
    assert_eq!(fs::read(save)?, b"{}\n");
    // A bad save and a divergent earlier turn must report that turn first.
    File::options()
        .write(true)
        .open(case.join("prefix-1.jsonl"))?
        .write_all(b"!")?;
    let both = root.join("damaged-prefix-and-save");
    let failure = summary(
        cli().arg("--commute-verify").arg(&case).arg(&both),
        &both,
        false,
    )?;
    assert_eq!(failure["checks"]["prefix_1"]["first"]["tick"], 0);
    assert_eq!(
        serde_json::from_slice::<Value>(&fs::read(case.join("summary.json"))?)?,
        report
    );
    fs::remove_dir_all(root)?;
    Ok(())
}

#[test]
fn worker_rejects_bad_inputs_and_existing_outputs() -> Result<()> {
    let root = workspace()?;
    let save = root.join("save.json");
    fs::write(&save, b"{}\n")?;
    for option in ["--save", "--resume"] {
        let turns = root.join(format!("{option}.jsonl"));
        let output = cli()
            .args(["--commute-run", "2"])
            .arg(&turns)
            .arg(option)
            .arg(&save)
            .output()?;
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert_eq!(fs::read(&save)?, b"{}\n");
        if option == "--resume" && turns.try_exists()? {
            assert_eq!(fs::metadata(turns)?.len(), 0);
        }
    }
    let turns = root.join("existing.jsonl");
    fs::write(&turns, b"keep\n")?;
    assert!(
        !cli()
            .args(["--commute-run", "1"])
            .arg(&turns)
            .output()?
            .status
            .success()
    );
    assert_eq!(fs::read(turns)?, b"keep\n");
    assert!(
        !cli()
            .args(["--commute-run", "3"])
            .arg(root.join("bad.jsonl"))
            .output()?
            .status
            .success()
    );
    fs::remove_dir_all(root)?;
    Ok(())
}
