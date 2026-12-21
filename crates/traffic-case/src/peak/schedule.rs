//! Two disjoint directions, a single ordered commit, no cross-tick lookahead.
use super::{
    Counts, START, STEPS,
    motion::{Pose, Road},
};
use crate::workday::Request;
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
    fn add(&mut self, elapsed: u128, frames: &[Batch; 2], parallel: bool) {
        self.ticks.push(elapsed);
        let (west, east) = (frames[0].ns, frames[1].ns);
        self.west += west;
        self.east += east;
        self.other += elapsed.saturating_sub(if parallel {
            west.max(east)
        } else {
            west + east
        });
    }
    fn report(mut self) -> Value {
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
      "worst_second":u64::from(START)+u64::try_from(worst).unwrap_or_default(),
      "slowest":stage, "over_250_ms":self.ticks.iter().filter(|&&n|n>250_000_000).count()})
    }
}

/// Alternate which schedule runs first. Only one is timed at a time.
/// The same immutable requests feed completely independent motion states.
pub(super) fn compare(
    requests: &[Vec<Request>; 2],
    end: u32,
    mut observe: impl FnMut(u32, &[Batch; 2], &[Batch; 2]) -> Result<(), String>,
) -> Result<Value, String> {
    if end <= START {
        return Err("Empty peak".into());
    }
    let mut west = Road::new(&requests[0], true)?;
    let mut east = Road::new(&requests[1], false)?;
    let mut left = Road::new(&requests[0], true)?;
    let mut right = Road::new(&requests[1], false)?;
    let mut serial = [Batch::default(), Batch::default()];
    let mut parallel = [Batch::default(), Batch::default()];
    let (mut one, mut two) = (Cost::default(), Cost::default());
    thread::scope(|scope| {
        let (tx, rx) = sync_channel::<(u32, Batch)>(0);
        let (reply, back) = sync_channel(0);
        let child = thread::Builder::new()
            .name("east-peak".into())
            .spawn_scoped(scope, move || {
                while let Ok((second, mut batch)) = rx.recv() {
                    let result = batch.run(&mut right, second).map(|()| batch);
                    if reply.send(result).is_err() {
                        break;
                    }
                }
            })
            .map_err(|e| e.to_string())?;
        let mut run = || -> Result<(), String> {
            for second in START..end {
                for paired in [second % 2 == 1, second % 2 == 0] {
                    let t = Instant::now();
                    if paired {
                        tx.send((second, std::mem::take(&mut parallel[1])))
                            .map_err(|_| "East worker stopped")?;
                        parallel[0].run(&mut left, second)?;
                        parallel[1] = back.recv().map_err(|_| "Missing east result")??;
                        two.add(t.elapsed().as_nanos(), &parallel, true);
                    } else {
                        serial[0].run(&mut west, second)?;
                        serial[1].run(&mut east, second)?;
                        one.add(t.elapsed().as_nanos(), &serial, false);
                    }
                }
                observe(second, &serial, &parallel)?;
            }
            Ok(())
        };
        let result = run();
        drop((tx, back));
        child.join().map_err(|_| "East worker panicked")?;
        result
    })?;
    Ok(json!({"one":one.report(),"two":two.report()}))
}
