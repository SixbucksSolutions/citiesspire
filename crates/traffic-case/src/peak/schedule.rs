//! Two disjoint directions, a single ordered commit, no cross-tick lookahead.
use super::{
    Counts, START, STEPS,
    motion::{Pose, Road},
};
use crate::workday::DemandEvent;
use serde_json::{Value, json};
use std::{sync::mpsc::sync_channel, thread, time::Instant};

#[derive(Default)]
pub(super) struct Batch {
    pub counts: [Counts; STEPS],
    pub poses: Vec<Pose>,
    pub ends: [usize; STEPS],
    pub ns: u128,
}
impl Batch {
    fn run(&mut self, road: &mut Road<'_>, second: u32) -> Result<(), String> {
        let now = Instant::now();
        self.poses.clear();
        for sub in 0..STEPS {
            self.counts[sub] = road.step(
                second,
                u8::try_from(sub).map_err(|_| "Bad substep")?,
                &mut self.poses,
            )?;
            self.ends[sub] = self.poses.len();
        }
        self.ns = now.elapsed().as_nanos();
        Ok(())
    }
    pub fn at(&self, sub: usize) -> &[Pose] {
        let start = if sub == 0 { 0 } else { self.ends[sub - 1] };
        &self.poses[start..self.ends[sub]]
    }
}

#[derive(Default)]
struct Cost {
    ticks: Vec<u128>,
    west: u128,
    east: u128,
    other: u128,
}
impl Cost {
    fn add(&mut self, elapsed: u128, west: u128, east: u128, parallel: bool) {
        self.ticks.push(elapsed);
        self.west += west;
        self.east += east;
        self.other += elapsed.saturating_sub(if parallel {
            west.max(east)
        } else {
            west + east
        });
    }
    fn report(mut self, start: u32) -> Value {
        let wall: u128 = self.ticks.iter().sum();
        let worst = self
            .ticks
            .iter()
            .enumerate()
            .max_by_key(|(_, n)| **n)
            .map_or(0, |(i, _)| i);
        self.ticks.sort_unstable();
        let p95 = (95 * self.ticks.len()).div_ceil(100) - 1;
        let mut stage = "West movement";
        if self.east > self.west {
            stage = "East movement"
        }
        if self.other > self.west.max(self.east) {
            stage = "Coordination"
        }
        json!({"ticks":self.ticks.len(),"wall_ns":wall,"west_ns":self.west,"east_ns":self.east,
      "coord_ns":self.other,"p95_ns":self.ticks[p95],"worst_ns":self.ticks.last(),
      "worst_second":u64::from(start)+u64::try_from(worst).unwrap_or_default(),
      "slowest":stage, "over_250_ms":self.ticks.iter().filter(|&&n|n>250_000_000).count()})
    }
}

/// Alternate which schedule runs first. Only one is timed at a time.
/// The same immutable demand feed completely independent motion states.
pub(super) fn compare(
    demand: &[Vec<DemandEvent>; 2],
    end: u32,
    mut observe: impl FnMut(u32, &[Batch; 2], &[Batch; 2]) -> Result<(), String>,
) -> Result<Value, String> {
    let roads = || -> Result<_, String> {
        Ok([Road::new(&demand[0], true)?, Road::new(&demand[1], false)?])
    };
    paired(
        START..end,
        roads()?,
        roads()?,
        |batch: &mut Batch, road, sec| {
            batch.run(road, sec)?;
            Ok(batch.ns)
        },
        |sec, a, b| {
            observe(sec, a, b)?;
            Ok(false)
        },
    )
}

/// Advance independent directions in one- and two-worker schedules. A
/// consumer can stop after the exact final movement of a draining run.
pub(crate) fn paired<R: Send, B: Default + Send>(
    range: std::ops::Range<u32>,
    [mut west, mut east]: [R; 2],
    [mut left, mut right]: [R; 2],
    advance: impl Fn(&mut B, &mut R, u32) -> Result<u128, String> + Sync,
    mut observe: impl FnMut(u32, &[B; 2], &[B; 2]) -> Result<bool, String>,
) -> Result<Value, String> {
    if range.is_empty() {
        return Err("Empty traffic interval".into());
    }
    let start = range.start;
    let mut serial = [B::default(), B::default()];
    let mut parallel = [B::default(), B::default()];
    let advance = &advance;
    let (mut one, mut two) = (Cost::default(), Cost::default());
    thread::scope(|scope| {
        let (tx, rx) = sync_channel::<(u32, B)>(0);
        let (reply, back) = sync_channel(0);
        let child = thread::Builder::new()
            .name("east-traffic".into())
            .spawn_scoped(scope, move || {
                while let Ok((second, mut batch)) = rx.recv() {
                    let result = advance(&mut batch, &mut right, second).map(|time| (batch, time));
                    if reply.send(result).is_err() {
                        break;
                    }
                }
            })
            .map_err(|e| e.to_string())?;
        let run = || -> Result<(), String> {
            for second in range {
                for paired in [second % 2 == 1, second % 2 == 0] {
                    let t = Instant::now();
                    if paired {
                        tx.send((second, std::mem::take(&mut parallel[1])))
                            .map_err(|_| "East worker stopped")?;
                        let w = advance(&mut parallel[0], &mut left, second)?;
                        let (batch, e) = back.recv().map_err(|_| "Missing east result")??;
                        parallel[1] = batch;
                        two.add(t.elapsed().as_nanos(), w, e, true);
                    } else {
                        let w = advance(&mut serial[0], &mut west, second)?;
                        let e = advance(&mut serial[1], &mut east, second)?;
                        one.add(t.elapsed().as_nanos(), w, e, false);
                    }
                }
                if observe(second, &serial, &parallel)? {
                    break;
                }
            }
            Ok(())
        };
        let result = run();
        drop((tx, back));
        child.join().map_err(|_| "East worker panicked")?;
        result
    })?;
    Ok(json!({"one":one.report(start),"two":two.report(start)}))
}

/// Advance the same case in a one-worker and a two-worker schedule, taking
/// turns to go first. Only the time each reports is counted. One run moves both
/// directions, so its time is not divided between them. The consumer can stop
/// after the exact final movement of a draining run.
pub(crate) fn alternate<R, B: Default>(
    range: std::ops::Range<u32>,
    mut one: R,
    mut two: R,
    advance: impl Fn(&mut R, &mut [B; 2], usize) -> Result<u128, String>,
    mut observe: impl FnMut(u32, &[B; 2], &[B; 2]) -> Result<bool, String>,
) -> Result<Value, String> {
    if range.is_empty() {
        return Err("Empty traffic interval".into());
    }
    let start = range.start;
    let mut serial = [B::default(), B::default()];
    let mut parallel = [B::default(), B::default()];
    let mut costs = [Cost::default(), Cost::default()];
    for second in range {
        for workers in if second % 2 == 1 { [2, 1] } else { [1, 2] } {
            let time = if workers == 1 {
                advance(&mut one, &mut serial, 1)?
            } else {
                advance(&mut two, &mut parallel, 2)?
            };
            costs[workers - 1].add(time, 0, 0, false);
        }
        if observe(second, &serial, &parallel)? {
            break;
        }
    }
    let [one, two] = costs.map(|cost| cost.report(start));
    Ok(json!({"one":one,"two":two}))
}
