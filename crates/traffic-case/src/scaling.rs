//! Standalone native timing and a separate, bounded two-schedule replay check.
use super::{HELP, emit};
use serde_json::{Value, json};
use std::ffi::OsString;
use std::path::Path;
use std::sync::mpsc::sync_channel;
use std::thread;
use traffic_case::{
    merge::scaling::{self, MOVEMENTS},
    stream_compare,
};

fn count(s: &OsString) -> Result<usize, String> {
    s.to_str()
        .and_then(|x| x.parse().ok())
        .ok_or_else(|| HELP.into())
}

fn check(links: usize, workers: usize, dir: &Path, inject: bool) -> Result<Value, String> {
    if !dir.is_dir() {
        return Err("Expected an existing evidence directory".into());
    }
    thread::scope(|scope| {
        let start = |n, damage: bool| {
            let (tx, rx) = sync_channel::<Result<Vec<u8>, String>>(2);
            let h = scope.spawn(move || {
                let mut step = 0;
                let mut send = |line: Vec<u8>| {
                    let value = if damage && step == 239 {
                        let mut row: Value =
                            serde_json::from_slice(&line).map_err(|e| e.to_string())?;
                        row["state"]["sample"]["ledger"][1] = json!(0);
                        let mut changed = serde_json::to_vec(&row).map_err(|e| e.to_string())?;
                        changed.push(b'\n');
                        changed
                    } else {
                        line
                    };
                    step += 1;
                    tx.send(Ok(value))
                        .map_err(|_| "Comparison stopped".to_owned())
                };
                let result = scaling::run(links, n, Some(&mut send));
                if let Err(ref error) = result {
                    let _ = tx.send(Err(error.clone()));
                }
                result
            });
            (h, rx)
        };
        let (a, rx) = start(1, false);
        let (b, ry) = start(workers, inject);
        let result = stream_compare::compare(rx.into_iter(), ry.into_iter(), MOVEMENTS, dir);
        // Drop receivers on mismatch before joining bounded producers.
        let reference = a.join().map_err(|_| "Reference stopped")?;
        let trial = b.join().map_err(|_| "Candidate stopped")?;
        let mut comparison = result?;
        if comparison["passed"] == true {
            let first = reference?;
            let second = trial?;
            if first["traffic"] != second["traffic"] {
                return Err("Changed trip ledger".into());
            }
            comparison["traffic"] = second["traffic"].clone();
        }
        comparison["links"] = json!(links);
        comparison["workers"] = json!(workers);
        comparison["injected"] = json!(inject);
        Ok(comparison)
    })
}

pub(super) fn execute(args: &[OsString]) -> Result<(), String> {
    let result = match args {
        [_, links, workers] if args[0] == "--scale" => {
            scaling::run(count(links)?, count(workers)?, None)?
        }
        [flag, links, workers, dir, tail @ ..] if flag == "--scale-check" => {
            let inject = match tail {
                [] => false,
                [s] if s == "--inject" => true,
                _ => return Err(HELP.into()),
            };
            check(count(links)?, count(workers)?, Path::new(dir), inject)?
        }
        _ => return Err(HELP.into()),
    };
    emit(&mut std::io::stdout().lock(), &result)?;
    if result["passed"] == false {
        return Err("Traffic records differ".into());
    }
    Ok(())
}
