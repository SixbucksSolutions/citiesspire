//! Matched morning demand on the five-lane Bay Bridge corridor.
pub(crate) mod motion;
pub(crate) mod record;
mod reference;
pub(crate) mod schedule;
use crate::{
    merge::corridor::peak_paths,
    workday::{self, DemandEvent},
};
use schedule::Batch;
use serde_json::{Value, json};
use std::{
    fs::{self, File},
    io::Write,
    path::Path,
    time::Instant,
};

const START: u32 = 3 * 3600;
const CUTOFF: u32 = 10 * 3600;
const STEPS: usize = 12;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Counts {
    pub requested: usize,
    pub active: usize,
    pub offmap: usize,
    pub waiting: usize,
    pub arrived: usize,
    pub exit_queue: usize,
}

impl Counts {
    fn array(self) -> [usize; 6] {
        [
            self.requested,
            self.active,
            self.offmap,
            self.waiting,
            self.arrived,
            self.exit_queue,
        ]
    }
    fn object(self) -> Value {
        json!({"requested":self.requested,"active":self.active,"offmap":self.offmap,"arrived":self.arrived,
    "waiting":self.waiting,"unfinished":self.active+self.offmap,"exit_queue":self.exit_queue})
    }
}

struct FixedPaths<'a>(&'a Value);

impl workday::Routes for FixedPaths<'_> {
    fn endpoints(&self, side: usize, slot: u32) -> Result<(&str, &str), String> {
        let path = self.0[["west", "east"][side]][slot as usize % 5]
            .as_array()
            .ok_or("Missing peak path")?;
        Ok((
            path.first()
                .and_then(Value::as_str)
                .ok_or("Missing peak origin")?,
            path.last()
                .and_then(Value::as_str)
                .ok_or("Missing peak destination")?,
        ))
    }
}

fn demand(workers: usize, paths: &Value) -> Result<[Vec<DemandEvent>; 2], String> {
    let mut sides = [Vec::new(), Vec::new()];
    workday::run_on(42, workers, &FixedPaths(paths), |r| {
        if (START..CUTOFF).contains(&r.second) {
            sides[usize::from(r.direction == "east")].push(r);
        }
        Ok(())
    })?;
    Ok(sides)
}

fn bytes(v: &Value) -> Result<Vec<u8>, String> {
    serde_json::to_vec(v).map_err(|e| e.to_string())
}

fn save(path: &Path, v: &Value) -> Result<(), String> {
    let mut file = File::create_new(path).map_err(|e| e.to_string())?;
    file.write_all(&bytes(v)?)
        .and_then(|()| file.write_all(b"\n"))
        .and_then(|()| file.flush())
        .map_err(|e| e.to_string())
}

fn matched(
    dir: &Path,
    step: usize,
    sub: usize,
    a: &[Batch; 2],
    b: &[Batch; 2],
) -> Result<(), String> {
    for d in 0..2 {
        let x = a[d].at(sub);
        let y = b[d].at(sub);
        let left = a[d].counts[sub];
        let right = b[d].counts[sub];
        if left != right || x != y {
            let first = (0..x.len().max(y.len())).find(|&i| x.get(i) != y.get(i));
            let pose = |poses: &[motion::Pose]| {
                first
                    .and_then(|i| poses.get(i))
                    .map(|p| json!([p.slot, p.lane, p.front, p.speed]))
            };
            save(
                &dir.join("difference.json"),
                &json!({"step":step,"substep":sub,"direction":(["west","east"][d]),
     "one":left.array(),"two":right.array(),"expected":pose(x),"actual":pose(y)}),
            )?;
            return Err(format!("Worker disagreement at movement {step}"));
        }
        if left.requested != left.arrived + left.offmap + left.active
            || left.active != x.len()
            || !(left.offmap..=left.offmap + left.active).contains(&left.waiting)
            || left.exit_queue > left.waiting - left.offmap
        {
            return Err(format!("Unbalanced traffic at movement {step}, side {d}"));
        }
    }
    Ok(())
}

pub(crate) fn compare_inputs(
    dir: &Path,
    a: &[Vec<DemandEvent>; 2],
    b: &[Vec<DemandEvent>; 2],
) -> Result<(), String> {
    // The two proposal schedules create demand events independently. Check the
    // first differing pair in city time, even if it occurs in the east.
    let mismatch = (0..2)
        .filter_map(|d| {
            let i = (0..a[d].len().max(b[d].len())).find(|&i| a[d].get(i) != b[d].get(i))?;
            let second = [a[d].get(i), b[d].get(i)]
                .into_iter()
                .flatten()
                .map(|r| r.second)
                .min()?;
            Some((second, d, i))
        })
        .min();
    if let Some((second, d, i)) = mismatch {
        save(
            &dir.join("difference.json"),
            &json!({"second":second,"direction":(["west","east"][d]),
            "one":a[d].get(i).map(DemandEvent::record),"two":b[d].get(i).map(DemandEvent::record)}),
        )?;
        return Err(format!("Demand differs at second {second}"));
    }
    Ok(())
}

fn arrivals(
    trips: &[Vec<DemandEvent>; 2],
    second: u32,
    counts: [Counts; 2],
    prior: &mut [usize; 2],
) -> Result<Vec<u8>, String> {
    let mut ids = Vec::new();
    for d in 0..2 {
        let stop = counts[d].requested;
        for trip in trips[d].get(prior[d]..stop).ok_or("Bad demand cursor")? {
            if trip.second != second {
                return Err("Demand event on wrong tick".into());
            }
            let mut r = trip.record();
            r["lane"] = json!(1 + trip.slot % 5);
            ids.push(r);
        }
        prior[d] = stop;
    }
    serde_json::to_vec(&ids).map_err(|e| e.to_string())
}

fn stage(
    root: &Path,
    paths: &Value,
    full: &[Vec<DemandEvent>; 2],
    quarters: u32,
    end: u32,
) -> Result<Value, String> {
    let percent = quarters * 25;
    if !(START + 1..=CUTOFF).contains(&end) || !matches!(quarters, 1 | 2 | 4) {
        return Err("Invalid peak window".into());
    }
    let seconds = usize::try_from(end - START).map_err(|_| "Bad interval")?;
    let trips = full.each_ref().map(|rows| {
        rows.iter()
            .filter(|r| r.second < end && r.slot % 4 < quarters)
            .cloned()
            .collect::<Vec<_>>()
    });
    let first = Instant::now();
    let west = reference::run(&trips[0], true, START, end)?;
    let east = reference::run(&trips[1], false, START, end)?;
    let fifo_ns = first.elapsed().as_nanos();
    let dimensions = [motion::DECK_START, motion::EXIT_START, motion::END];
    let setup = bytes(
        &json!({"scenario":"morning_peak","model":"fixed-path-v1","paths":paths,"steps_per_tick":STEPS,
     "start":START,"cutoff":end,"percent":percent,"stations_mm":dimensions,"duration":seconds*STEPS-1}),
    )?;
    let path = root.join(format!("peak-{percent}.jsonl"));
    let mut log = record::Log::new(&path)?;
    let mut at = [0, 0];
    let mut step = 0;
    let mut last = [Counts::default(); 2];
    let begun = Instant::now();
    let execution = schedule::compare(&trips, end, |second, one, two| {
        let idx = usize::try_from(second - START).map_err(|_| "Invalid index")?;
        let fifo = [west[idx], east[idx]];
        for sub in 0..STEPS {
            matched(root, step, sub, one, two)?;
            let pair = [one[0].counts[sub], one[1].counts[sub]];
            let other = [two[0].counts[sub], two[1].counts[sub]];
            let start = Instant::now();
            let born = if sub == 0 {
                arrivals(&trips, second, pair, &mut at)?
            } else {
                b"[]".to_vec()
            };
            let init = if step == 0 { setup.as_slice() } else { &[] };
            let view = |batch: &[Batch; 2]| -> Result<Vec<u8>, String> {
                if (second + 1).is_multiple_of(60) && sub + 1 == STEPS {
                    bytes(&record::minute(second, batch, fifo, &trips[0])?)
                } else {
                    Ok(Vec::new())
                }
            };
            let a = record::line(step, sub, pair, &born, &view(one)?, init)?;
            let b = record::line(step, sub, other, &born, &view(two)?, init)?;
            if a != b {
                fs::write(root.join("one-difference.jsonl"), &a).map_err(|e| e.to_string())?;
                fs::write(root.join("two-difference.jsonl"), &b).map_err(|e| e.to_string())?;
                return Err(format!("Different serialized turn at {step}"));
            }
            log.commit(a, &b, pair, start.elapsed().as_nanos())?;
            last = pair;
            step += 1;
        }
        if [fifo[0].requested, fifo[1].requested] != at {
            return Err("Reference demand mismatch".into());
        }
        Ok(())
    });
    let loop_ns = begun.elapsed().as_nanos();
    let proof = log.finish(&path, seconds * STEPS);
    let (timing, receipt) = match (execution, proof) {
        (Ok(timing), Ok(receipt)) => (timing, receipt),
        (Err(run), Err(writer)) => return Err(format!("{run}. {writer}")),
        (Err(error), _) | (_, Err(error)) => return Err(error),
    };
    if at != trips.each_ref().map(Vec::len) {
        return Err("Lost demand event".into());
    }
    let reference = [west[seconds - 1], east[seconds - 1]];
    Ok(
        json!({"percent":percent,"receipt":receipt,"metrics":timing,"loop_ns":loop_ns,"fifo_ns":fifo_ns,
   "micro":last.map(Counts::object),"fifo":reference.map(Counts::object),"trucks":trips.each_ref().map(|r|r.iter().filter(|v|v.truck).count())}),
    )
}

/// Produce a new directory. No existing or incomplete stream can qualify as a new check.
pub fn check(dir: &Path) -> Result<Value, String> {
    fs::create_dir(dir).map_err(|e| format!("Create a new peak directory: {e}"))?;
    let paths = peak_paths()?;
    let trips = demand(1, &paths)?;
    compare_inputs(dir, &trips, &demand(2, &paths)?)?;
    let mut stages = Vec::new();
    for frac in [1, 2, 4] {
        let result = stage(dir, &paths, &trips, frac, CUTOFF)?;
        eprintln!(
            "{}%: {} movements matched",
            result["percent"], result["receipt"]["matched"]
        );
        stages.push(result);
    }
    let result = json!({"schema":"citiesspire.morning-peak.v1","passed":true,"release":!cfg!(debug_assertions),
   "os":std::env::consts::OS,"arch":std::env::consts::ARCH,"seed":42,"start":START,"cutoff":CUTOFF,
   "steps_per_tick":STEPS,"stages":stages});
    save(&dir.join("summary.json"), &result)?;
    Ok(result)
}

#[cfg(test)]
mod tests;
