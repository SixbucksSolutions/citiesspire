//! Exact post-movement state for the two corridor policies. The caller binds
//! the configuration and public slot mapping before restoring internal slots.
use super::{Body, CAPACITY, Config, GATE, MotionState, Policy, Pose, occupies};
use crate::merge::{Request, number};
use serde_core::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

fn bits(n: f64) -> String {
    format!("{:016x}", n.to_bits())
}

fn nonnegative(value: &Value) -> Result<f64, String> {
    let text = value.as_str().ok_or("Missing motion bits")?;
    let raw = u64::from_str_radix(text, 16).map_err(|_| "Invalid motion bits")?;
    let n = f64::from_bits(raw);
    if !n.is_finite() || n.is_sign_negative() || bits(n) != text {
        return Err("Expected finite nonnegative canonical motion bits".into());
    }
    Ok(n)
}

fn destination(cfg: &Config, r: &Request) -> Option<u8> {
    match cfg.policy {
        Policy::Mandatory if r.lane == 3 => Some(2),
        Policy::West { destination } if r.slot == 1 => Some(destination),
        _ => None,
    }
}

// A vehicle starts from rest. Both the acceleration and the speed limit
// bound its possible progress even before accounting for waiting or turns.
fn elapsed(r: &Request, step: usize) -> Result<f64, String> {
    let age = u32::try_from(step.checked_sub(r.arrival).ok_or("Premature motion")?)
        .map_err(|_| "Invalid motion age")?;
    Ok(f64::from(age) + 1.0)
}

fn reach(cfg: &Config, r: &Request, step: usize) -> Result<f64, String> {
    let t = elapsed(r, step)?;
    Ok(t * r.top.min(cfg.accel * (t + 1.0) / 2.0) + cfg.epsilon)
}

impl Body {
    fn checkpoint(&self, cfg: &Config) -> Value {
        json!({
            "id":cfg.requests[self.slot].id, "slot":self.slot, "lane":self.lane,
            "target":self.target, "x":bits(self.x), "speed":bits(self.speed),
            "start":bits(self.start), "braking":self.braking, "optional":self.optional,
            "last":self.last, "delayed":self.delayed, "committed":self.committed,
        })
    }

    fn decode(row: &Value) -> Result<Self, String> {
        Ok(Self {
            slot: number(&row["slot"])?,
            lane: u8::deserialize(&row["lane"]).map_err(|_| "Invalid source lane")?,
            target: Option::deserialize(&row["target"]).map_err(|_| "Invalid target lane")?,
            x: nonnegative(&row["x"])?,
            speed: nonnegative(&row["speed"])?,
            start: nonnegative(&row["start"])?,
            braking: row["braking"].as_bool().ok_or("Invalid braking state")?,
            last: Option::deserialize(&row["last"]).map_err(|_| "Invalid finish step")?,
            // Neither corridor policy can pass or commit to an alternate
            // route. The canonical comparison below enforces these values.
            optional: false,
            delayed: 0,
            committed: false,
        })
    }

    fn validate(
        &self,
        cfg: &Config,
        r: &Request,
        step: usize,
        yielded: bool,
    ) -> Result<(), String> {
        let rear = self.x - r.length;
        if rear >= cfg.end
            || self.x > reach(cfg, r, step)?
            || self.speed > r.top
            || self.speed > elapsed(r, step)? * cfg.accel + cfg.epsilon
            || (self.speed > 0.0 && self.speed < cfg.epsilon)
            || (self.braking && self.speed >= r.top - cfg.braking_delta)
            || (self.occupies(2)
                && cfg.receiver_release.is_some_and(|release| step < release)
                && self.x > f64::from(GATE))
        {
            return Err("Invalid live motion or receiver position".into());
        }

        let dest = destination(cfg, r);
        let limit = if cfg.policy == Policy::Mandatory && r.lane == 3 {
            cfg.merge_end - cfg.change - r.length - cfg.gap
        } else {
            cfg.end
        };
        let cleared = rear >= self.start + cfg.change;
        let valid = match (self.target, self.last) {
            (None, None) => {
                self.lane == r.lane
                    && self.start.to_bits() == 0
                    && (dest.is_none() || self.x <= limit)
                    && (!yielded || self.x >= cfg.merge_start)
                    && (dest.is_none() || yielded || self.x - self.speed < cfg.merge_start)
            }
            (Some(target), None) => self.lane == r.lane && Some(target) == dest && !cleared,
            (None, Some(last)) => {
                Some(self.lane) == dest
                    && (r.arrival..=step).contains(&last)
                    && cleared
                    && self.start + cfg.change + r.length <= reach(cfg, r, last)?
                    && rear - self.start - cfg.change
                        <= (elapsed(r, step)? - elapsed(r, last)? + 1.0) * r.top + cfg.epsilon
            }
            (Some(_), Some(_)) => false,
        };
        if !valid
            || ((self.target.is_some() || self.last.is_some())
                && !(cfg.merge_start..=limit.min(self.x)).contains(&self.start))
        {
            return Err("Inconsistent lane claim or change history".into());
        }
        Ok(())
    }
}

impl MotionState {
    pub(in crate::merge) fn snapshot(&self, cfg: &Config) -> Value {
        // Keep admission order, including the queue's FIFO order. Only the
        // published pose list is sorted by slot.
        let cars: Vec<_> = self.cars.iter().map(|c| c.checkpoint(cfg)).collect();
        json!({"cars":cars, "pending":self.pending, "yielded":self.yielded,
            "completed":self.completed})
    }

    pub(in crate::merge) fn poses(&self, cfg: &Config) -> Vec<Pose> {
        let mut poses: Vec<_> = self.cars.iter().map(|c| c.pose(cfg)).collect();
        poses.sort_by_key(|p| p.slot);
        poses
    }

    pub(in crate::merge) fn restore(
        cfg: &Config,
        step: usize,
        saved: &Value,
    ) -> Result<Self, String> {
        if step >= cfg.max_steps
            || !matches!(
                cfg.policy,
                Policy::Mandatory | Policy::West { destination: 3 | 5 }
            )
        {
            return Err("Unsupported motion boundary or policy".into());
        }
        let rows = saved["cars"].as_array().ok_or("Missing live vehicles")?;
        let pending =
            Vec::<usize>::deserialize(&saved["pending"]).map_err(|_| "Invalid pending queue")?;
        let yielded =
            Vec::<bool>::deserialize(&saved["yielded"]).map_err(|_| "Invalid yield flags")?;
        let n = cfg.requests.len();
        if rows.len() > n || pending.len() > n || yielded.len() != n {
            return Err("Invalid motion roster size".into());
        }
        let mut present = BTreeSet::new();
        let mut cars = Vec::new();
        for row in rows {
            let car = Body::decode(row)?;
            let r = cfg.requests.get(car.slot).ok_or("Unknown live vehicle")?;
            if r.arrival > step || !present.insert(car.slot) {
                return Err("Early or duplicate live vehicle".into());
            }
            car.validate(cfg, r, step, yielded[car.slot])?;
            cars.push(car);
        }
        let mut prior = None;
        for &slot in &pending {
            let r = cfg.requests.get(slot).ok_or("Unknown pending slot")?;
            let key = (r.arrival, slot);
            if r.arrival > step
                || yielded[slot]
                || !present.insert(slot)
                || prior.is_some_and(|k| k >= key)
                || !cars.iter().any(|c| {
                    // Admission ran before movement. Near the entrance all
                    // bodies still travel straight in their original lane.
                    let blocker = &cfg.requests[c.slot];
                    (blocker.arrival, c.slot) < key
                        && c.occupies(r.lane)
                        && c.x - c.speed - blocker.length <= cfg.gap + cfg.epsilon
                })
            {
                return Err("Inconsistent pending admissions".into());
            }
            prior = Some(key);
        }
        let mut completed = 0;
        for (slot, r) in cfg.requests.iter().enumerate() {
            if yielded[slot] && (r.arrival > step || destination(cfg, r).is_none()) {
                return Err("Impossible yield history".into());
            }
            if r.arrival <= step && !present.contains(&slot) {
                if reach(cfg, r, step)? < cfg.end + r.length
                    || (cfg.receiver_release.is_some_and(|release| step < release)
                        && (r.lane == 2 || destination(cfg, r) == Some(2)))
                {
                    return Err("Premature vehicle retirement".into());
                }
                completed += 1;
            }
        }
        let state = Self {
            cars,
            pending,
            yielded,
            completed,
        };
        state.check_claims(cfg)?;
        // Re-encode against trusted demand to bind every vehicle ID and
        // count, and reject unknown keys or missing nullable fields.
        if state.snapshot(cfg) != *saved {
            return Err("Motion checkpoint does not match its manifest or schema".into());
        }
        Ok(state)
    }

    fn check_claims(&self, cfg: &Config) -> Result<(), String> {
        let mut used = 0;
        for car in &self.cars {
            let rear = car.x - cfg.requests[car.slot].length;
            if cfg.receiver_release.is_some()
                && car.occupies(2)
                && occupies(car.x, cfg.requests[car.slot].length)
            {
                used += 1;
            }
            for other in &self.cars {
                if car.slot != other.slot
                    && other.x <= car.x
                    && (other.occupies(car.lane) || car.target.is_some_and(|t| other.occupies(t)))
                    && rear - other.x < cfg.gap - cfg.epsilon
                {
                    return Err("Overlapping lane claims".into());
                }
            }
        }
        if used > CAPACITY {
            return Err("Receiver over capacity".into());
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn east() -> Result<Config, String> {
        let doc = crate::input::parse(include_bytes!(
            "../../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))?;
        let mut cfg = Config::load(&doc)?;
        cfg.receiver_release = Some(980);
        Ok(cfg)
    }

    fn verify_boundaries(cfg: &Config, open: usize) -> Result<(), String> {
        let mut live = MotionState::new(cfg);
        for step in 0..cfg.max_steps {
            let frame = live.advance(cfg, step, open)?;
            let saved = live.snapshot(cfg);
            let restored =
                MotionState::restore(cfg, step, &saved).map_err(|e| format!("Step {step}: {e}"))?;
            assert!(restored.cars == live.cars);
            assert_eq!(restored.yielded, live.yielded);
            assert_eq!(restored.pending, live.pending);
            assert_eq!(restored.completed, live.completed);
            let poses = restored.poses(cfg);
            assert_eq!(poses.len(), frame.vehicles.len());
            for (p, q) in poses.iter().zip(frame.vehicles) {
                assert_eq!((p.slot, p.lane, p.target), (q.slot, q.lane, q.target));
                assert_eq!(p.x.to_bits(), q.x.to_bits());
                assert_eq!(p.speed.to_bits(), q.speed.to_bits());
                assert_eq!(p.y.to_bits(), q.y.to_bits());
            }
            if live.completed == cfg.requests.len() {
                return Ok(());
            }
        }
        Err("Approach failed to drain".into())
    }

    #[test]
    fn every_held_approach_boundary_round_trips() -> Result<(), String> {
        verify_boundaries(&east()?, 0)?;
        verify_boundaries(&crate::merge::west::config(3)?, 800)
    }

    #[test]
    fn queued_slots_must_be_due_unique_and_in_admission_order() -> Result<(), String> {
        let mut cfg = east()?;
        for r in &mut cfg.requests[..3] {
            r.arrival = 0;
            r.lane = 1;
        }
        let mut live = MotionState::new(&cfg);
        live.advance(&cfg, 0, 0)?;
        let mut saved = live.snapshot(&cfg);
        assert_eq!(MotionState::restore(&cfg, 0, &saved)?.pending, vec![1, 2]);
        for slots in [[1, 1], [2, 1], [1, 3], [0, 1]] {
            saved["pending"] = json!(slots);
            assert!(MotionState::restore(&cfg, 0, &saved).is_err());
        }
        saved["pending"] = json!([1]);
        saved["completed"] = json!(1);
        assert!(MotionState::restore(&cfg, 0, &saved).is_err());
        Ok(())
    }

    #[test]
    fn local_motion_stays_retired_after_its_last_step() -> Result<(), String> {
        let mut cfg = east()?;
        cfg.requests.truncate(1);
        cfg.requests[0].lane = 1;
        cfg.requests[0].arrival = 0;
        cfg.receiver_release = None;
        cfg.end = 100.0;
        let mut live = MotionState::new(&cfg);
        for step in 0..100 {
            live.advance(&cfg, step, 0)?;
        }
        let saved = live.snapshot(&cfg);
        let restored = MotionState::restore(&cfg, 418, &saved)?;
        assert_eq!(restored.completed, 1);
        assert!(restored.poses(&cfg).is_empty());
        Ok(())
    }

    #[test]
    fn rejects_corrupt_rosters_bits_and_claims() -> Result<(), String> {
        let cfg = crate::merge::west::config(3)?;
        let mut state = MotionState::new(&cfg);
        for step in 0..=418 {
            state.advance(&cfg, step, 800)?;
        }
        let saved = state.snapshot(&cfg);
        assert_eq!(saved["cars"][1]["target"], 3);
        for (pointer, replacement) in [
            ("/cars/1/id", saved["cars"][0]["id"].clone()),
            ("/cars/1/slot", json!(0)),
            ("/cars/1/slot", json!(9999)),
            ("/cars/1/lane", json!(255)),
            ("/cars/1/target", json!(5)),
            ("/cars/1/target", Value::Null),
            ("/cars/1/start", json!(bits(0.0))),
            ("/cars/1/speed", json!(bits(2.0))),
            ("/cars/1/speed", json!(bits(f64::INFINITY))),
            ("/cars/1/x", json!(bits(f64::NAN))),
            ("/cars/1/x", json!("3FF0000000000000")),
            ("/cars/1/x", json!("1")),
            ("/cars/1/x", json!(710)),
            ("/cars/1/last", json!(418)),
            ("/cars/1/optional", json!(true)),
            ("/cars/1/delayed", json!(1)),
            ("/cars/1/committed", json!(true)),
            ("/pending", json!([0])),
            ("/yielded/0", json!(true)),
            ("/completed", json!(1)),
        ] {
            let mut bad = saved.clone();
            *bad.pointer_mut(pointer).ok_or("Missing test field")? = replacement;
            assert!(MotionState::restore(&cfg, 418, &bad).is_err(), "{pointer}");
        }
        let mut bad = saved.clone();
        bad["cars"][0]
            .as_object_mut()
            .ok_or("Expected vehicle")?
            .remove("last");
        assert!(MotionState::restore(&cfg, 418, &bad).is_err());
        let mut bad = saved.clone();
        bad["extra"] = Value::Null;
        assert!(MotionState::restore(&cfg, 418, &bad).is_err());
        // A through vehicle intrudes on the truck's reserved destination.
        let mut bad = saved.clone();
        bad["cars"][3]["x"] = saved["cars"][1]["x"].clone();
        assert!(MotionState::restore(&cfg, 418, &bad).is_err());
        Ok(())
    }
}
