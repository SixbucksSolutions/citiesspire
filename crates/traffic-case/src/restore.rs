//! Standalone checkpoint commands. Only the verifier opens the reference.
use super::{HELP, emit, read, write_turn};
use serde_json::{Value, json};
use std::ffi::{OsStr, OsString};
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use traffic_case::{input, merge::corridor::recovery, stream_compare::compare_suffix};

const AFTER: usize = 418;
const FIRST: usize = AFTER + 1;
const END: usize = 1134;
const RELEASE: usize = 980;
// Slot 0 in the east_crossing merge.json creation manifest.
const CAR: &str = "vehicle_be32354d-0346-4552-abad-b4497353b775";

fn step(arg: &OsStr) -> Result<usize, String> {
    arg.to_str()
        .and_then(|text| text.parse().ok())
        .ok_or_else(|| "Expected an unsigned step".into())
}

fn create(path: &Path) -> Result<File, String> {
    File::create_new(path).map_err(|e| format!("Create new {}: {e}", path.display()))
}

fn directory(path: &Path) -> Result<(), String> {
    fs::create_dir(path).map_err(|e| format!("Create new result directory: {e}"))
}

fn save(path: &Path, data: &Value) -> Result<(), String> {
    let mut file = BufWriter::new(create(path)?);
    emit(&mut file, data)?;
    file.flush().map_err(|e| e.to_string())
}

fn resume(path: &OsStr, delay: bool) -> Result<(), String> {
    let bytes = read(path, input::LIMIT)?;
    let mut out = BufWriter::new(io::stdout().lock());
    recovery::resume(&bytes, delay, |record| write_turn(&mut out, &record))?;
    out.flush().map_err(|e| e.to_string())
}

fn report(root: &Path, result: &Value) -> Result<(), String> {
    save(&root.join("summary.json"), result)?;
    emit(&mut io::stdout().lock(), result)?;
    if result["passed"] != true {
        return Err("Comparison failed. See summary.json and the saved evidence.".into());
    }
    Ok(())
}

fn run(child: &mut Command, out: Stdio) -> Result<(), String> {
    let status = child
        .stdin(Stdio::null())
        .stdout(out)
        .status()
        .map_err(|e| format!("Launch traffic-case: {e}"))?;
    if !status.success() {
        return Err(format!("Corridor process failed with {status}"));
    }
    Ok(())
}

fn check(root: &Path) -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    directory(root)?;
    let reference = root.join("uninterrupted.jsonl");
    let checkpoint = root.join("checkpoint.json");
    let resumed = root.join("resumed.jsonl");
    let delayed = root.join("delayed.jsonl");
    run(
        Command::new(&exe).args(["--corridor", "held", "2"]),
        create(&reference)?.into(),
    )?;
    run(
        Command::new(&exe)
            .arg("--save-corridor")
            .arg(AFTER.to_string())
            .arg(&checkpoint),
        Stdio::null(),
    )?;
    // Each process has exited before the next starts. Both read the same save.
    let snapshot = || read(checkpoint.as_os_str(), input::LIMIT);
    let original = snapshot()?;
    let mut unchanged = true;
    for (path, delay) in [(&resumed, false), (&delayed, true)] {
        let mut child = Command::new(&exe);
        child.arg("--resume-corridor").arg(&checkpoint);
        if delay {
            child.arg("--delay-gate");
        }
        run(&mut child, create(path)?.into())?;
        unchanged &= snapshot()? == original;
    }
    let clean = compare_suffix(&reference, &resumed, FIRST, END, root)?;
    let delayed = compare_suffix(&reference, &delayed, FIRST, END, root)?;
    let first = &delayed["first"];
    let passed = unchanged
        && clean["passed"] == true
        && clean["matched"] == END - FIRST + 1
        && delayed["passed"] == false
        && delayed["matched"] == RELEASE - FIRST
        && first["tick"] == RELEASE
        && first["field"] != "record"
        && first["vehicle_ids"]
            .as_array()
            .is_some_and(|ids| ids.iter().any(|id| id == CAR));
    report(
        root,
        &json!({
            "passed":passed, "after":AFTER, "first":FIRST, "end":END,
            "clean":clean, "delayed":delayed
        }),
    )
}

pub(super) fn execute(args: &[OsString]) -> Result<(), String> {
    match args {
        [flag, after, path] if flag == "--save-corridor" => {
            save(Path::new(path), &recovery::save(step(after)?)?)
        }
        [flag, path] if flag == "--resume-corridor" => resume(path, false),
        [flag, path, delay] if flag == "--resume-corridor" && delay == "--delay-gate" => {
            resume(path, true)
        }
        [flag, full, suffix, first, end, root] if flag == "--compare-suffix" => {
            let (first, end) = (step(first)?, step(end)?);
            let root = Path::new(root);
            directory(root)?;
            let result = compare_suffix(Path::new(full), Path::new(suffix), first, end, root)?;
            report(root, &result)
        }
        [flag, root] if flag == "--restore-check" => check(Path::new(root)),
        _ => Err(HELP.into()),
    }
}
