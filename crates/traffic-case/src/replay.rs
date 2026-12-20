//! Run two independently scheduled native simulations with bounded lookahead.
//! The saved commands and diagnostic snapshots never enter the comparison.
use super::{TurnFormat, read};
use serde_core::Serialize;
use serde_json::{Value, json};
use std::ffi::OsStr;
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::Path;
use std::sync::mpsc::{SyncSender, sync_channel};
use std::time::{Duration, Instant};
use traffic_case::{input, merge::stream, stream_compare};

type Line = Result<Vec<u8>, String>;

#[derive(Default)]
struct Cost {
    produce: Duration,
    encode: Duration,
}

#[derive(Clone, Copy)]
struct Plan {
    seed: i64,
    waves: usize,
    wave: usize,
    open: usize,
}

impl Plan {
    fn parse(bytes: &[u8]) -> Result<Self, String> {
        let obj = input::parse(bytes)?;
        let count = |v: &Value| {
            v.as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or("Expected integer input")
        };
        let gate = &obj["gate"];
        let p = Self {
            seed: obj["seed"].as_i64().ok_or("Expected integer seed")?,
            waves: count(&obj["waves"])?,
            wave: count(&gate["wave"])?,
            open: count(&gate["open_step"])?,
        };
        if !(1..=4096).contains(&p.waves)
            || p.wave >= p.waves
            || !matches!(p.open, 230 | 231)
            || p.record() != obj
        {
            return Err("Unsupported replay input or gate command".into());
        }
        Ok(p)
    }

    fn load(file: &OsStr) -> Result<Self, String> {
        Self::parse(&read(file, input::LIMIT)?)
    }

    fn record(self) -> Value {
        json!({"model":"stream-replay-v1","seed":self.seed,"waves":self.waves,
               "gate":{"direction":"east","wave":self.wave,"open_step":self.open}})
    }

    fn generate(
        self,
        workers: usize,
        cost: &mut Cost,
        mut write: impl FnMut(Vec<u8>) -> Result<(), String>,
    ) -> Result<(), String> {
        let mut start = Instant::now();
        stream::run(
            self.seed,
            self.waves,
            self.wave,
            self.open,
            workers,
            |turn| {
                cost.produce += start.elapsed();
                let encoding = Instant::now();
                let mut line = Vec::new();
                turn.serialize(&mut serde_json::Serializer::with_formatter(
                    &mut line, TurnFormat,
                ))
                .map_err(|e| e.to_string())?;
                line.push(b'\n');
                cost.encode += encoding.elapsed();
                write(line)?;
                start = Instant::now();
                Ok(())
            },
        )
    }

    fn send(self, workers: usize, tx: SyncSender<Line>) -> Cost {
        // Dropping the receiving iterators cancels both producers, including
        // a producer already blocked sending its next record.
        let mut cost = Cost::default();
        let result = self.generate(workers, &mut cost, |row| {
            tx.send(Ok(row)).map_err(|_| "Reader finished".to_owned())
        });
        if let Err(error) = result {
            let _ = tx.send(Err(error));
        }
        cost
    }

    fn selected(self, step: usize) -> bool {
        let gate = self.wave * stream::WAVE + 230;
        let total = self.waves * stream::WAVE;
        [
            0,
            158,
            total / 2,
            gate - 1,
            gate,
            gate + 1,
            gate + 76,
            gate + 123,
            total - 1,
        ]
        .contains(&step)
    }
}

pub(super) fn export(file: &OsStr, count: &OsStr) -> Result<(), String> {
    let workers = match count.to_str() {
        Some("1") => 1,
        Some("2") => 2,
        _ => return Err("Expected one or two workers".into()),
    };
    let mut out = BufWriter::new(io::stdout().lock());
    Plan::load(file)?.generate(workers, &mut Cost::default(), |row| {
        out.write_all(&row).map_err(|e| e.to_string())
    })?;
    out.flush().map_err(|e| e.to_string())
}

fn save(path: &Path, bytes: &[u8]) -> Result<(), String> {
    File::create_new(path)
        .and_then(|mut f| f.write_all(bytes))
        .map_err(|e| e.to_string())
}

fn compare(a: Plan, b: Plan, root: &Path) -> Result<Value, String> {
    if a.seed != b.seed || a.waves != b.waves || a.wave != b.wave {
        return Err("Only the recorded gate step may differ".into());
    }
    fs::create_dir(root).map_err(|e| format!("Create fresh result directory: {e}"))?;
    let mut preview = Vec::new();
    let mut kept = 0;
    let mut timings = stream_compare::Timing::default();
    let (report, reference) = std::thread::scope(|scope| {
        let (tx, left) = sync_channel(1);
        let (ty, right) = sync_channel(1);
        let one = scope.spawn(move || a.send(1, tx));
        let two = scope.spawn(move || b.send(2, ty));
        let sampled = left.into_iter().enumerate().map(|(tick, row)| {
            if a.selected(tick)
                && let Ok(bytes) = &row
            {
                preview.extend_from_slice(bytes);
                kept += 1;
            }
            row
        });
        let result = stream_compare::timed(
            sampled,
            right.into_iter(),
            a.waves * stream::WAVE,
            root,
            &mut timings,
        );
        let reference = one.join().map_err(|_| "Reference simulation panicked")?;
        two.join().map_err(|_| "Candidate simulation panicked")?;
        result.map(|report| (report, reference))
    })?;
    save(&root.join("preview.jsonl"), &preview)?;
    let manifest = json!({"schema":"citiesspire.stream-manifest.v1","engine":env!("CARGO_PKG_VERSION"),
        "turn_schema":"citiesspire.turn.v2","steps_per_wave":stream::WAVE,
        "reference":{"workers":1,"plan":a.record()},"candidate":{"workers":2,"plan":b.record()},
        "preview_rows":kept,"comparison":report});
    let encoded = serde_json::to_vec_pretty(&manifest).map_err(|e| e.to_string())?;
    save(&root.join("manifest.json"), &encoded)?;
    // Report elapsed intervals separately. These stages overlap across
    // threads and production includes projection to the canonical value.
    let mut result = manifest;
    result["cost_ns"] = json!({
        "produce":reference.produce.as_nanos(), "encode":reference.encode.as_nanos(),
        "compare":timings.equality.as_nanos(), "validate":timings.validation.as_nanos()
    });
    Ok(result)
}

pub(super) fn check(file: &OsStr, other: &OsStr, out: &OsStr) -> Result<(), String> {
    let mut result = compare(Plan::load(file)?, Plan::load(other)?, Path::new(out))?;
    #[cfg(target_os = "linux")]
    if let Ok(status) = fs::read_to_string("/proc/self/status")
        && let Some(kib) = status
            .lines()
            .find_map(|line| line.strip_prefix("VmHWM:"))
            .and_then(|s| s.split_whitespace().next())
            .and_then(|v| v.parse::<u64>().ok())
    {
        result["peak_bytes"] = json!(kib * 1024);
    }
    result["preview_bytes"] = json!(
        fs::metadata(Path::new(out).join("preview.jsonl"))
            .map_err(|e| e.to_string())?
            .len()
    );
    writeln!(io::stdout().lock(), "{result}").map_err(|e| e.to_string())?;
    if result["comparison"]["passed"] != true {
        return Err("Replay diverged, see the saved first pair".into());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn strict_manifest_and_constant_preview_bound() -> Result<(), String> {
        let p = Plan {
            seed: 42,
            waves: 4096,
            wave: 4095,
            open: 231,
        };
        let row = p.record();
        let restored = Plan::parse(row.to_string().as_bytes())?;
        assert_eq!(restored.record(), row);
        assert_eq!(
            (0..p.waves * stream::WAVE)
                .filter(|i| p.selected(*i))
                .count(),
            9
        );
        for (key, value) in [
            ("unknown", json!(1)),
            ("waves", json!(0)),
            ("waves", json!(4097)),
            ("seed", json!(1.2)),
        ] {
            let mut bad = row.clone();
            bad[key] = value;
            assert!(Plan::parse(bad.to_string().as_bytes()).is_err());
        }
        for (key, value) in [
            ("direction", json!("west")),
            ("wave", json!(4096)),
            ("open_step", json!(232)),
        ] {
            let mut bad = row.clone();
            bad["gate"][key] = value;
            assert!(Plan::parse(bad.to_string().as_bytes()).is_err());
        }
        Ok(())
    }
}
