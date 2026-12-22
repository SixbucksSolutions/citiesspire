//! Full-resolution Bay Bridge departures and clearance.
mod follow;
mod motion;
mod network;
mod policy;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Counts {
    pub requested: usize,
    pub active: usize,
    pub offmap: usize,
    pub waiting: usize,
    pub arrived: usize,
    pub unserved: usize,
}
mod ledger;
mod record;
use crate::{
    peak::{compare_inputs, record::Log, schedule::paired},
    workday::{self, DemandEvent},
};
use ledger::{Ledger, frame};
use motion::{Decision, Event, LaneChange, Pass, Pose, Road};
pub(crate) use network::Network;
use serde_json::{Value, json};
use std::{fs, path::Path, time::Instant};

const STEPS: usize = 12;
const DAY: u32 = 86_400;
const MIDNIGHT: usize = 86_400 * STEPS;
const LIMIT: u32 = 2 * DAY;
// Small per-movement records can reach the line limit long before the
// 16 MiB capacity limit. Keep both bounds and never stall on storage.
const MAX_LINES: usize = 32_768;

impl Counts {
    fn array(self) -> [usize; 6] {
        [
            self.requested,
            self.active,
            self.offmap,
            self.waiting,
            self.arrived,
            self.unserved,
        ]
    }
    fn object(self) -> Value {
        json!({"requested":self.requested,"active":self.active,"offmap":self.offmap,"waiting":self.waiting,
           "arrived":self.arrived,"unserved":self.unserved,"unfinished":self.active+self.offmap})
    }
}

#[derive(Default)]
struct Batch {
    decisions: [Option<Decision>; STEPS],
    lateral: [Vec<LaneChange>; STEPS],
    passes: [Vec<Pass>; STEPS],
    counts: [Counts; STEPS],
    bodies: Vec<Pose>,
    changes: Vec<Event>,
    ends: [(usize, usize); STEPS],
}

impl Batch {
    fn poses(&self, i: usize) -> &[Pose] {
        let start = if i == 0 { 0 } else { self.ends[i - 1].0 };
        &self.bodies[start..self.ends[i].0]
    }
    fn events(&self, i: usize) -> &[Event] {
        let start = if i == 0 { 0 } else { self.ends[i - 1].1 };
        &self.changes[start..self.ends[i].1]
    }
    fn run(&mut self, road: &mut Road<'_>, second: u32) -> Result<u128, String> {
        let start = Instant::now();
        self.bodies.clear();
        self.changes.clear();
        for sub in 0..STEPS {
            self.counts[sub] = road.step(
                second,
                u8::try_from(sub).map_err(|_| "Invalid substep")?,
                &mut self.bodies,
                &mut self.changes,
            )?;
            self.decisions[sub] = road.decision();
            self.lateral[sub].clear();
            self.lateral[sub].extend_from_slice(road.lane_changes());
            self.passes[sub].clear();
            self.passes[sub].extend_from_slice(road.active_passes());
            self.ends[sub] = (self.bodies.len(), self.changes.len());
        }
        Ok(start.elapsed().as_nanos())
    }
}

impl workday::Routes for [Network; 2] {
    fn endpoints(&self, side: usize, slot: u32) -> Result<(&str, &str), String> {
        let net = &self[side];
        let path = &net.paths[net.route(slot)];
        let last = *path.last().ok_or("Empty workday path")?;
        Ok((&net.links[path[0]].key, &net.links[last].key))
    }
}

pub(crate) fn networks() -> Result<[Network; 2], String> {
    Ok([Network::new(true)?, Network::new(false)?])
}

fn demand(workers: usize, net: &[Network; 2]) -> Result<[Vec<DemandEvent>; 2], String> {
    let mut sides = [Vec::with_capacity(117_000), Vec::with_capacity(114_000)];
    workday::run_on(42, workers, net, |r| {
        let d = usize::from(r.direction == "east");
        if r.second >= DAY || r.slot as usize != sides[d].len() {
            return Err("Invalid day clock or slot".into());
        }
        sides[d].push(r);
        Ok(())
    })?;
    check_totals(&sides)?;
    Ok(sides)
}

fn check_totals(sides: &[Vec<DemandEvent>; 2]) -> Result<(), String> {
    if sides.each_ref().map(Vec::len) != [117_000, 114_000]
        || sides.iter().flatten().filter(|r| r.truck).count() != 5960
    {
        return Err("Unexpected #0051 class or direction totals".into());
    }
    Ok(())
}

struct Peak {
    elapsed: usize,
    active: usize,
    counts: [Counts; 2],
    trucks: usize,
    poses: [Vec<Pose>; 2],
}

impl Peak {
    fn update(&mut self, elapsed: usize, counts: [Counts; 2], trucks: usize, poses: [&[Pose]; 2]) {
        let active = counts[0].active + counts[1].active;
        if active > self.active {
            self.elapsed = elapsed;
            self.active = active;
            self.counts = counts;
            self.trucks = trucks;
            for (dest, source) in self.poses.iter_mut().zip(poses) {
                dest.clear();
                dest.extend_from_slice(source);
            }
        }
    }
}

fn full_day(
    dir: &Path,
    net: &[Network; 2],
    trips: &[Vec<DemandEvent>; 2],
    mut tracks: Option<&mut [follow::Track; 2]>,
    mut experiment: Option<&mut policy::Experiment>,
) -> Result<Value, String> {
    let make = || -> Result<_, String> {
        let mut roads = [
            Road::new(&net[0], &trips[0], true)?,
            Road::new(&net[1], &trips[1], false)?,
        ];
        if let Some(selected) = &tracks {
            for (road, track) in roads.iter_mut().zip(selected.iter()) {
                road.watch(track.slot);
            }
        }
        if let Some(test) = &experiment {
            for road in &mut roads {
                road.set_policy(test.policy);
            }
        }
        Ok(roads)
    };
    let mut setup = json!({"scenario":"full_day","model":"gateway-day-v1","route_policy":"slot-routes-v1","steps_per_tick":STEPS,
    "day_seconds":DAY,"safety_seconds":LIMIT,"networks":net.each_ref().map(ledger::layout)});
    if let Some(test) = &experiment {
        test.configure(&mut setup);
    }
    let mut book = [
        Ledger::new(&net[0], trips[0].len()),
        Ledger::new(&net[1], trips[1].len()),
    ];
    let mut high = Peak {
        elapsed: 0,
        active: 0,
        counts: [Counts::default(); 2],
        trucks: 0,
        poses: Default::default(),
    };
    let mut midnight = None;
    let mut last = None;
    let mut peak = None;
    let mut steps = 0;
    let mut cleared = false;
    let mut max_wait = 0;
    let mut max_outside = 0;
    let mut in_system = [0u64; 2];
    let mut births = Vec::new();
    let serial = make()?;
    let parallel = make()?;
    let path = dir.join("day.jsonl");
    let mut log = Log::with_limit(&path, MAX_LINES)?;
    let mut failed_at = None;
    let begun = Instant::now();
    let result = paired(
        0..LIMIT,
        serial,
        parallel,
        Batch::run,
        |second, one, two| {
            for sub in 0..STEPS {
                record::agree(dir, steps, sub, one, two)?;
                if let Some(selected) = &mut tracks {
                    for (d, track) in selected.iter_mut().enumerate() {
                        track.compare(dir, steps, &one[d], &two[d])?;
                    }
                }
                let counts = one.each_ref().map(|b| b.counts[sub]);
                births.clear();
                for d in 0..2 {
                    // Integrate outstanding trips independently of exit timestamps.
                    let previous = book[d].arrived;
                    book[d].verify(
                        &net[d],
                        &trips[d],
                        steps,
                        counts[d],
                        one[d].events(sub),
                        &mut births,
                    )?;
                    in_system[d] +=
                        u64::try_from(book[d].requested - previous).map_err(|_| "Bad total")?;
                }
                let elapsed = steps + 1;
                let poses = one.each_ref().map(|b| b.poses(sub));
                let trucks = book[0].trucks + book[1].trucks;
                high.update(elapsed, counts, trucks, poses);
                max_wait = max_wait.max(counts[0].waiting + counts[1].waiting);
                max_outside = max_outside.max(counts[0].offmap + counts[1].offmap);
                let active = counts[0].active + counts[1].active;
                cleared = elapsed >= MIDNIGHT && active + counts[0].offmap + counts[1].offmap == 0;
                let terminal = cleared || (second + 1 == LIMIT && sub + 1 == STEPS);
                if let Some(test) = &mut experiment {
                    test.observe(steps, terminal, [one, two], net, trips)?;
                }
                let sampled = elapsed.is_multiple_of(if elapsed <= MIDNIGHT {
                    300 * STEPS
                } else {
                    60 * STEPS
                }) || terminal;
                let start = Instant::now();
                let bytes = serde_json::to_vec(&births).map_err(|e| e.to_string())?;
                let view = |batch: &[Batch; 2]| -> Result<_, String> {
                    if sampled {
                        Ok(Some(frame(
                            elapsed,
                            counts,
                            trucks,
                            batch.each_ref().map(|b| b.poses(sub)),
                            net,
                        )?))
                    } else {
                        Ok(None)
                    }
                };
                let first = view(one)?;
                let header = (steps == 0).then_some(&setup);
                // The exact maximum can occur between five-minute samples.
                // Include it in the terminal record so the viewer can check
                // the summary's heat map against the recorded turn bytes.
                if terminal {
                    peak = Some(frame(
                        high.elapsed,
                        high.counts,
                        high.trucks,
                        high.poses.each_ref().map(Vec::as_slice),
                        net,
                    )?);
                }
                let a = record::line(steps, one, &bytes, first.as_ref(), header, peak.as_ref())?;
                let b = record::line(
                    steps,
                    two,
                    &bytes,
                    view(two)?.as_ref(),
                    header,
                    peak.as_ref(),
                )?;
                if a != b {
                    fs::write(dir.join("one-difference.jsonl"), &a).map_err(|e| e.to_string())?;
                    fs::write(dir.join("two-difference.jsonl"), &b).map_err(|e| e.to_string())?;
                    return Err(format!("Worker turn mismatch at {steps}"));
                }
                if !log.append(a, &b, active, 0, start.elapsed().as_nanos())? {
                    // Finish traffic even if this recording cannot be used.
                    failed_at.get_or_insert(steps);
                }
                steps = elapsed;
                if steps == MIDNIGHT {
                    midnight = first.clone();
                }
                if terminal {
                    last = first;
                    return Ok(true);
                }
            }
            Ok(false)
        },
    );
    let loop_ns = begun.elapsed().as_nanos();
    let receipt = log.finish(&path, steps);
    let (metrics, mut receipt) = match (result, receipt) {
        (Ok(m), Ok(r)) => (m, r),
        (Err(e), Err(w)) => return Err(format!("{e}. {w}")),
        (Err(e), _) => return Err(e),
        (_, Err(e)) => {
            let failure = json!({"passed":false,"recorded":false,"reason":e,
            "first_observed":failed_at,"steps":steps,"cleared":cleared,
            "midnight":midnight,"final":last});
            record::save(&dir.join("incomplete.json"), &failure)
                .map_err(|error| format!("{e}. Could not save failure summary: {error}"))?;
            return Err(e);
        }
    };
    receipt
        .as_object_mut()
        .ok_or("Missing receipt")?
        .remove("peak_west_exit");
    if receipt["peak_active"] != high.active
        || book.each_ref().map(|b| b.requested) != [117000, 114000]
        || book.iter().any(|b| b.routes.contains(&0))
    {
        return Err("Incomplete load or peak mismatch".into());
    }
    if cleared {
        for d in 0..2 {
            book[d].final_check(&net[d])?;
            if in_system[d] != book[d].cost {
                return Err("Trip time reconciliation failed".into());
            }
        }
    }
    let peak = peak.ok_or("Missing peak sample")?;
    Ok(
        json!({"schema":"citiesspire.full-day.v1","seed":42,"workers":[1,2],"steps":steps,
     "passed":cleared,"cleared":cleared,"cutoff":!cleared,"limit_seconds":LIMIT,
     "max_lines":MAX_LINES,"max_bytes":16*1024*1024,
     "clearance_steps":cleared.then_some(steps-MIDNIGHT),"peak_active":high.active,"peak_elapsed":high.elapsed,
     "peak":peak,"midnight":midnight.ok_or("No midnight")?,"final":last.ok_or("No final state")?,
     "peak_waiting":max_wait,"peak_offmap":max_outside,"route_counts":[book[0].routes,book[1].routes],
     "last_exit_elapsed":book.each_ref().map(|b|b.last_exit),"arrived_travel_steps":book.each_ref().map(|b|b.cost),
     "transfers":book.each_ref().map(|b|b.transferred),"trucks_arrived":book.each_ref().map(|b|b.finished_trucks),
     "receipt":receipt,"metrics":metrics,"loop_ns":loop_ns,"os":std::env::consts::OS,"arch":std::env::consts::ARCH,
     "release":!cfg!(debug_assertions)}),
    )
}

/// Run each original trip through its assigned path. Keep the exact final
/// rear-clearance step, or persist the unfinished ledger at the safety limit.
pub fn check(dir: &Path) -> Result<Value, String> {
    run(dir, None, None)
}

/// Replay a complete, externally supplied Bay Bridge plan on both worker schedules.
/// Resolve retries and validate the closed batch before creating any output.
/// Worker agreement alone does not establish equality to the accepted workday.
pub fn check_proposals(
    dir: &Path,
    proposals: impl IntoIterator<Item = Result<citiesspire_traffic_trip::TripProposal, String>>,
) -> Result<Value, String> {
    let start = Instant::now();
    let net = networks()?;
    let trips = workday::submit_batch(42, &net, proposals)?;
    check_totals(&trips)?;
    fs::create_dir(dir).map_err(|e| format!("Create new full-day directory: {e}"))?;
    let mut report = full_day(dir, &net, &trips, None, None)?;
    report["demand_source"] = json!("external-bay-workday-v1");
    report["run_ns"] = json!(start.elapsed().as_nanos());
    record::save(&dir.join("summary.json"), &report)?;
    Ok(report)
}

/// Follow one zero-based trip slot in each direction of the seed-42 day.
pub fn follow_day(dir: &Path, slots: [u32; 2]) -> Result<Value, String> {
    if slots[0] >= 117_000 || slots[1] >= 114_000 {
        return Err("Expected west slot 0..116999 and east slot 0..113999".into());
    }
    run(dir, Some(slots), None)
}

/// Keep the workday identical except for discretionary passing permission.
/// Tracking an odd west slot changes permission only in the toggle case.
pub fn policy_day(dir: &Path, mode: &str, west_slot: Option<u32>) -> Result<Value, String> {
    let experiment = policy::Experiment::new(mode, west_slot)?;
    run(dir, None, Some(experiment))
}

fn run(
    dir: &Path,
    slots: Option<[u32; 2]>,
    mut experiment: Option<policy::Experiment>,
) -> Result<Value, String> {
    fs::create_dir(dir).map_err(|e| format!("Create new full-day directory: {e}"))?;
    let start = Instant::now();
    let net = networks()?;
    let trips = demand(1, &net)?;
    compare_inputs(dir, &trips, &demand(2, &net)?)?;
    let mut tracks = slots.map(|ids| {
        std::array::from_fn(|i| follow::Track::new(&net[i], &trips[i][ids[i] as usize]))
    });
    let mut report = full_day(dir, &net, &trips, tracks.as_mut(), experiment.as_mut())?;
    if let Some(test) = experiment {
        report["policy"] = test.save(dir, &net, &trips)?;
    }
    report["run_ns"] = json!(start.elapsed().as_nanos());
    if let Some(tracks) = tracks
        && report["cleared"] == true
    {
        report["follow"] = follow::save(dir, &tracks)?;
    }
    record::save(&dir.join("summary.json"), &report)?;
    Ok(report)
}

#[cfg(test)]
mod tests;
