//! Paired observations for #0119. The policy is an input to motion. The
//! chosen camera, per-slot counters and output files never feed it back.
pub(super) use super::crossing::Policy;
use super::{Batch, DemandEvent, Event, Network, Pose, STEPS};
use serde_core::{Serializer, ser::SerializeMap};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fmt::Write as _,
    fs::{self, File},
    io::Write,
    path::Path,
};

#[cfg(test)]
mod tests;

pub(super) struct Experiment {
    pub policy: Policy,
    mode: &'static str,
    west_slot: Option<u32>,
    runs: [Observation; 2],
}

impl Experiment {
    pub fn new(mode: &str, west_slot: Option<u32>) -> Result<Self, String> {
        if west_slot.is_some_and(|s| s >= 117_000 || s.is_multiple_of(2)) {
            return Err("Expected an odd west slot in 1..116999".into());
        }
        let (mode, policy) = match mode {
            "mandatory" => ("mandatory", Policy::Mandatory),
            "all" => ("all", Policy::All),
            "mixed" => ("mixed", Policy::Mixed),
            "toggle" => (
                "toggle",
                Policy::Toggle(west_slot.ok_or("Toggle requires a west slot")?),
            ),
            _ => return Err("Expected mandatory, all, mixed or toggle".into()),
        };
        Ok(Self {
            policy,
            mode,
            west_slot,
            runs: Default::default(),
        })
    }

    pub fn configure(&self, setup: &mut Value) {
        // Leave the original #0080 input and all turn bytes unchanged
        // for mandatory. Record only the slot that affects decisions.
        if self.policy != Policy::Mandatory {
            let toggle = if let Policy::Toggle(s) = self.policy {
                Some(s)
            } else {
                None
            };
            setup["lane_policy"] = json!({"mode": self.mode, "toggle_slot": toggle});
        }
    }

    pub fn observe(
        &mut self,
        tick: usize,
        terminal: bool,
        batches: [&[Batch; 2]; 2],
        nets: &[Network; 2],
        demand: &[Vec<DemandEvent>; 2],
    ) -> Result<(), String> {
        for (run, pair) in self.runs.iter_mut().zip(batches) {
            let sub = tick % STEPS;
            for d in 0..2 {
                let side = &mut run.sides[d];
                if tick == 0 {
                    side.trips.resize(demand[d].len(), Trip::default());
                    side.motion.resize(demand[d].len(), Motion::default());
                }
                side.observe(tick, &pair[d], &nets[d], self.policy, d == 0)?;
            }
            if let Some(slot) = self.west_slot {
                let trip = &run.sides[0].trips[slot as usize];
                if trip.admit.is_some() && trip.exit.is_none() {
                    run.camera.observe(tick, slot, &pair[0], &demand[0])?;
                }
            }
            let elapsed = tick + 1;
            if terminal || elapsed.is_multiple_of(60 * STEPS) {
                let [w, e] = pair.each_ref().map(|b| b.counts[sub]);
                run.samples
                    .push([elapsed, w.waiting, e.waiting, w.offmap, e.offmap]);
            }
        }
        Ok(())
    }

    pub fn save(
        self,
        dir: &Path,
        nets: &[Network; 2],
        demand: &[Vec<DemandEvent>; 2],
    ) -> Result<Value, String> {
        let [one, two] = &self.runs;
        let bytes = self.encode(one, nets, demand)?;
        let other = self.encode(two, nets, demand)?;
        if bytes != other {
            store(&dir.join("one-policy-difference.json"), &bytes)?;
            store(&dir.join("two-policy-difference.json"), &other)?;
            return Err("Worker policy bytes diverged".into());
        }
        drop(other);
        let file = dir.join("policy.json");
        store(&file, &bytes)?;
        if fs::read(&file).map_err(|e| e.to_string())? != bytes {
            return Err("Saved policy bytes changed".into());
        }
        let mut hex = String::with_capacity(64);
        for b in Sha256::digest(&bytes) {
            write!(hex, "{b:02x}").map_err(|e| e.to_string())?;
        }
        Ok(
            json!({"mode":self.mode,"west_slot":self.west_slot,"bytes":bytes.len(),"sha256":hex,
            "waiting_steps":one.sides.each_ref().map(|s|s.waiting),
            "offmap_steps":one.sides.each_ref().map(|s|s.offmap)}),
        )
    }

    fn encode(
        &self,
        run: &Observation,
        nets: &[Network; 2],
        demand: &[Vec<DemandEvent>; 2],
    ) -> Result<Vec<u8>, String> {
        let elapsed = run.samples.last().ok_or("Missing terminal policy sample")?[0];
        let mut trips = [Vec::new(), Vec::new()];
        for d in 0..2 {
            let side = &run.sides[d];
            let mut waiting = 0u64;
            let mut offmap = 0u64;
            for ((trip, motion), r) in side.trips.iter().zip(&side.motion).zip(&demand[d]) {
                let departure = r.second as usize * STEPS;
                let outside = trip.admit.unwrap_or(elapsed) - departure;
                let wait = outside + motion.stopped as usize;
                waiting += wait as u64;
                offmap += outside as u64;
                trips[d].push((
                    departure,
                    trip.admit,
                    trip.exit,
                    motion.starts,
                    motion.braking_steps,
                    wait,
                    trip.passes,
                    r.truck,
                    nets[d].route(r.slot),
                    self.policy.allows(d == 0, r.slot),
                ));
            }
            if trips[d].len() != demand[d].len() || waiting != side.waiting || offmap != side.offmap
            {
                return Err("Policy waiting time or trip count did not reconcile".into());
            }
        }
        // Serialize typed arrays directly instead of constructing a JSON
        // object for every field of all 231,000 trips.
        let mut bytes = Vec::new();
        let mut writer = serde_json::Serializer::new(&mut bytes);
        let mut encode = || -> serde_json::Result<()> {
            let mut map = writer.serialize_map(None)?;
            map.serialize_entry("schema", "citiesspire.policy-day.v1")?;
            map.serialize_entry("mode", self.mode)?;
            map.serialize_entry("west_slot", &self.west_slot)?;
            map.serialize_entry("trips", &trips)?;
            map.serialize_entry("events", &run.sides.each_ref().map(|s| &s.events))?;
            map.serialize_entry("samples", &run.samples)?;
            map.serialize_entry("trajectory", &run.camera.driver)?;
            map.serialize_entry("truck", &run.camera.truck)?;
            map.end()
        };
        encode().map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        Ok(bytes)
    }
}

fn store(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let mut output = File::create_new(path).map_err(|e| e.to_string())?;
    output
        .write_all(bytes)
        .and_then(|()| output.sync_data())
        .map_err(|e| e.to_string())
}

#[derive(Default)]
struct Observation {
    sides: [Side; 2],
    samples: Vec<[usize; 5]>,
    camera: Camera,
}

#[derive(Default)]
struct Side {
    trips: Vec<Trip>,
    // Only these compact counters need updates on every pose.
    motion: Vec<Motion>,
    events: Vec<(usize, u32, usize, usize, bool)>,
    waiting: u64,
    offmap: u64,
}

#[derive(Clone, Default)]
struct Motion {
    speed: i32,
    braking: bool,
    starts: u32,
    braking_steps: u32,
    stopped: u32,
}

#[derive(Clone, Default)]
struct Trip {
    passes: u32,
    admit: Option<usize>,
    exit: Option<usize>,
}

impl Side {
    fn observe(
        &mut self,
        tick: usize,
        batch: &Batch,
        net: &Network,
        policy: Policy,
        west: bool,
    ) -> Result<(), String> {
        let sub = tick % STEPS;
        let counts = batch.counts[sub];
        self.waiting += counts.waiting as u64;
        self.offmap += counts.offmap as u64;
        for &event in batch.events(sub) {
            match event {
                Event::Admit(s) => self.trips[s as usize].admit = Some(tick),
                Event::Exit(s) => self.trips[s as usize].exit = Some(tick),
                Event::Transfer(..) => {}
            }
        }
        for e in &batch.lateral[sub] {
            if !policy.allows(west, e.vehicle) {
                return Err(format!("Lane change without permission at tick {tick}"));
            }
            let path = &net.paths[net.route(e.vehicle)];
            if e.start && path.contains(&e.from) {
                self.trips[e.vehicle as usize].passes += 1;
            }
            self.events.push((tick, e.vehicle, e.from, e.to, e.start));
        }
        // A brake episode starts with a decrease between two consecutive
        // on-road poses. Neither admission nor retirement invents a speed.
        for p in batch.poses(sub) {
            let motion = &mut self.motion[p.vehicle as usize];
            let braking = p.speed < motion.speed;
            motion.starts += u32::from(braking && !motion.braking);
            motion.braking_steps += u32::from(braking);
            motion.stopped += u32::from(p.speed == 0);
            motion.braking = braking;
            motion.speed = p.speed;
        }
        Ok(())
    }
}

#[derive(Default)]
struct Camera {
    driver: Vec<(usize, usize, i32, i32)>,
    truck: Vec<(usize, u32, usize, i32, i32)>,
    passing: Option<(u32, usize)>,
}

impl Camera {
    fn observe(
        &mut self,
        tick: usize,
        slot: u32,
        batch: &Batch,
        demand: &[DemandEvent],
    ) -> Result<(), String> {
        let sub = tick % STEPS;
        let poses = batch.poses(sub);
        let locate = |s| {
            poses
                .iter()
                .find(|p| p.vehicle == s)
                .ok_or_else(|| format!("Missing pose {s} at tick {tick}"))
        };
        let p = locate(slot)?;
        self.driver.push((tick, p.lane, p.front, p.speed));
        let mut returned = false;
        for e in batch.lateral[sub].iter().filter(|e| e.vehicle == slot) {
            if e.start && self.passing.is_none() {
                let leader = poses
                    .iter()
                    .filter(|q| q.lane == e.from && q.front > p.front)
                    .min_by_key(|q| q.front)
                    .ok_or("Missing passing leader")?;
                if !demand[leader.vehicle as usize].truck {
                    return Err("Passing leader is not a truck".into());
                }
                self.passing = Some((leader.vehicle, e.from));
            } else if !e.start
                && let Some((_, home)) = self.passing
            {
                returned = home == e.to;
            }
        }
        if let Some((s, _)) = self.passing {
            let Pose {
                lane, front, speed, ..
            } = *locate(s)?;
            self.truck.push((tick, s, lane, front, speed));
            if returned {
                self.passing = None;
            }
        }
        Ok(())
    }
}
