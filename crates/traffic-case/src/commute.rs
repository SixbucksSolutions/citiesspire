//! A process boundary for every schedule, save and restart. The simulator
//! receives only its own worker count and (on restart) one checkpoint.
use super::{HELP, emit, read, write_turn};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::env;
use std::ffi::OsString;
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use traffic_case::{
    input,
    merge::corridor::recovery,
    stream_compare::{compare, compare_suffix, lines},
};

const AFTER: usize = 418;
const LAST: usize = 1134;
// Accepted #0091 and #0093 bytes for this one fixed model, including LF.
// In addition to pairwise equality, catch the same regression in every run.
const HELD: &str = "f55440661c4de018baca9ec97cd92f338d9aed4f86091d12f8f0d63bff2dd978";
const SAVE: &str = "1402c61dfa9bcc8b26bf7fc392b1b7ab24a74b6e705bbcf03235ef93bd46af0b";

fn create(p: &Path) -> Result<BufWriter<File>, String> {
    File::create_new(p)
        .map(BufWriter::new)
        .map_err(|e| format!("Create {}: {e}", p.display()))
}

fn flush(out: &mut BufWriter<File>) -> Result<(), String> {
    out.flush().map_err(|e| e.to_string())
}

fn proc_field(path: &str, name: &str) -> Option<String> {
    fs::read_to_string(path).ok()?.lines().find_map(|line| {
        let (k, v) = line.split_once(':')?;
        (k.trim() == name).then(|| v.trim().to_owned())
    })
}

fn peak_kib() -> Option<u64> {
    if cfg!(target_os = "linux") {
        return proc_field("/proc/self/status", "VmHWM")?
            .strip_suffix(" kB")?
            .trim()
            .parse()
            .ok();
    }
    None
}

fn simulate(workers: usize, destination: &Path, options: &[OsString]) -> Result<(), String> {
    let (start, saving) = match options {
        [] => (None, None),
        [op, path] if op == "--resume" => (Some(read(path, input::LIMIT)?), None),
        [op, path] if op == "--save" => (None, Some(Path::new(path))),
        _ => return Err(HELP.into()),
    };
    let mut out = create(destination)?;
    let mut snapshot = saving.map(create).transpose()?;
    let first = if start.is_some() { AFTER + 1 } else { 0 };
    let last = if saving.is_some() { AFTER } else { LAST };
    let mut steps = 0;
    let mut output = Duration::ZERO;
    let elapsed = Instant::now();
    let checkpoint = recovery::commute(workers, start.as_deref(), saving.map(|_| AFTER), |turn| {
        if turn["tick"] != first + steps || first + steps > last {
            return Err("Unexpected commute step".into());
        }
        steps += 1;
        let writing = Instant::now();
        write_turn(&mut out, &turn)?;
        output += writing.elapsed();
        Ok(())
    })?;
    let finish = Instant::now();
    if steps != last - first + 1 {
        return Err("Incomplete commute".into());
    }
    match (&mut snapshot, checkpoint) {
        (Some(file), Some(value)) => {
            emit(file, &value)?;
            flush(file)?;
        }
        (None, None) => {}
        _ => return Err("Invalid save boundary".into()),
    }
    flush(&mut out)?;
    output += finish.elapsed();
    let native = elapsed
        .elapsed()
        .checked_sub(output)
        .ok_or("Invalid output clock")?;
    let peak = peak_kib();
    emit(
        &mut io::stdout().lock(),
        &json!({"workers":workers,"first":first,"last":last,"steps":steps,
   "native_ns":native.as_nanos(),"output_ns":output.as_nanos(),"peak_kib":peak}),
    )
}

struct Stage {
    key: &'static str,
    file: &'static str,
    workers: usize,
    save: Option<&'static str>,
    resume: Option<&'static str>,
}

impl Stage {
    fn launch(&self, root: &Path) -> Result<Value, String> {
        let mut child = Command::new(env::current_exe().map_err(|e| e.to_string())?);
        child
            .arg("--commute-run")
            .arg(self.workers.to_string())
            .arg(root.join(self.file));
        if let Some(path) = self.save {
            child.arg("--save").arg(root.join(path));
        }
        if let Some(path) = self.resume {
            child.arg("--resume").arg(root.join(path));
        }
        let begin = Instant::now();
        let result = child
            .stdin(Stdio::null())
            .output()
            .map_err(|e| e.to_string())?;
        let wall = begin.elapsed().as_nanos();
        if !result.status.success() {
            return Err(format!(
                "{} failed: {}",
                self.key,
                String::from_utf8_lossy(&result.stderr)
            ));
        }
        let mut row: Value = serde_json::from_slice(&result.stdout).map_err(|e| e.to_string())?;
        row["process_ns"] = json!(wall);
        row["stage"] = json!(self.key);
        Ok(row)
    }
}

fn stages() -> [Stage; 6] {
    let full = |key, file, workers| Stage {
        key,
        file,
        workers,
        save: None,
        resume: None,
    };
    [
        full("one", "one.jsonl", 1),
        full("pair", "two.jsonl", 2),
        Stage {
            save: Some("save-1.json"),
            ..full("prefix_1", "prefix-1.jsonl", 1)
        },
        Stage {
            resume: Some("save-1.json"),
            ..full("tail_2", "tail-2.jsonl", 2)
        },
        Stage {
            save: Some("save-2.json"),
            ..full("prefix_2", "prefix-2.jsonl", 2)
        },
        Stage {
            resume: Some("save-2.json"),
            ..full("tail_1", "tail-1.jsonl", 1)
        },
    ]
}

fn hex(bytes: &[u8]) -> Result<String, String> {
    use std::fmt::Write;
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        write!(s, "{b:02x}").map_err(|e| e.to_string())?;
    }
    Ok(s)
}

fn check_save(path: &Path) -> Result<(), String> {
    let bytes = read(path.as_os_str(), input::LIMIT)?;
    if hex(&Sha256::digest(bytes))? != SAVE {
        return Err("Checkpoint differs from the accepted step 418 save".into());
    }
    Ok(())
}

fn prove(root: &Path, dir: &Path, run: bool) -> Result<(), String> {
    fs::create_dir(dir).map_err(|e| format!("Create new evidence directory: {e}"))?;
    let reference = root.join("one.jsonl");
    let mut checks = json!({});
    let mut runs = Vec::new();
    let mut passed = true;
    for stage in stages() {
        if run {
            runs.push(stage.launch(root)?);
        }
        let path = root.join(stage.file);
        let check = if let Some(save) = stage.resume {
            check_save(&root.join(save))?;
            compare_suffix(&reference, &path, AFTER + 1, LAST, dir)?
        } else if stage.save.is_some() {
            compare(
                lines(&reference)?.take(AFTER + 1),
                lines(&path)?,
                AFTER + 1,
                dir,
            )?
        } else if stage.key == "pair" {
            compare(lines(&reference)?, lines(&path)?, LAST + 1, dir)?
        } else {
            continue;
        };
        passed = check["passed"] == true;
        checks[stage.key] = check;
        if !passed {
            break;
        }
        // A damaged save must not mask the earlier differing traffic turn.
        // Check the checkpoint before starting the new process.
        if let Some(save) = stage.save {
            check_save(&root.join(save))?;
        }
    }
    if passed {
        let mut digest = Sha256::new();
        for line in lines(&reference)? {
            digest.update(line?);
        }
        if hex(&digest.finalize())? != HELD {
            return Err("Shared commute differs from the accepted 26-trip recording".into());
        }
    }
    let cpu = if cfg!(target_os = "linux") {
        proc_field("/proc/cpuinfo", "model name")
    } else {
        None
    };
    let report = json!({"schema":"citiesspire.commute.v1","passed":passed,
    "operation":if run{"run"}else{"verify"},"after":AFTER,"end":LAST,
    "host":{"os":env::consts::OS,"arch":env::consts::ARCH,"cpu":cpu,
      "parallelism":std::thread::available_parallelism().ok().map(std::num::NonZeroUsize::get),
      "build":if cfg!(debug_assertions){"debug"}else{"release"}},
    "runs":runs,"checks":checks});
    let mut file = create(&dir.join("summary.json"))?;
    emit(&mut file, &report)?;
    flush(&mut file)?;
    emit(&mut io::stdout().lock(), &report)?;
    if !passed {
        return Err("Commute mismatch. See summary.json for the first difference.".into());
    }
    Ok(())
}

pub(super) fn execute(args: &[OsString]) -> Result<(), String> {
    match args {
        [flag, root] if flag == "--commute-check" => prove(Path::new(root), Path::new(root), true),
        [flag, root, dir] if flag == "--commute-verify" => {
            prove(Path::new(root), Path::new(dir), false)
        }
        [flag, w, path, rest @ ..] if flag == "--commute-run" => {
            let workers = match w.to_str() {
                Some("1") => 1,
                Some("2") => 2,
                _ => return Err(HELP.into()),
            };
            simulate(workers, Path::new(path), rest)
        }
        _ => Err(HELP.into()),
    }
}
