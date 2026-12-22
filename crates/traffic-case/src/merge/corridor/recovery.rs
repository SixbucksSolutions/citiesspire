//! Committed-boundary recovery for the bounded #0091 crossing.
//! No prefix, reference output, future poses, clock time or worker handles.
mod commute;
use super::{
    Config, Crossing, EAST_ENDS, MERGE, Network, STEPS, Stream, WEST_ENDS, WEST_OPEN, array,
    locate, number, west,
};
use crate::{
    identity::{self, VehicleId},
    input,
    merge::{motion::MotionState, policies::WEST_GATE, receiver, records},
};
pub use commute::{commute, timed_commute};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, BTreeSet};

const RELEASE: usize = 980;
const SCHEMA: &str = "citiesspire.native-corridor.checkpoint.v1";

struct Live {
    doc: Value,
    crossing: Crossing,
    east: Stream,
    west: Stream,
    prior_receiver: Vec<usize>,
    next: usize,
}

impl Stream {
    fn checkpoint(&self) -> Value {
        self.state.snapshot(&self.cfg)
    }
    fn load(&mut self, after: usize, v: &Value) -> Result<(), String> {
        self.state = MotionState::restore(&self.cfg, after, v)?;
        Ok(())
    }
}

fn digest(value: &Value) -> Result<String, String> {
    let bytes = serde_json::to_vec(value).map_err(|e| e.to_string())?;
    use std::fmt::Write;
    let mut hex = String::with_capacity(64);
    for b in Sha256::digest(bytes) {
        write!(&mut hex, "{b:02x}").map_err(|e| e.to_string())?;
    }
    Ok(hex)
}

impl Live {
    fn new() -> Result<Self, String> {
        let mut doc = input::parse(MERGE)?;
        input::validate(&doc)?;
        crate::identity::regenerate(&mut doc)?;
        let crossing = Crossing::new(Network::load()?, &doc)?;
        let west = Stream::new(west::config(crossing.net.target)?);
        let mut cfg = Config::load(&doc)?;
        cfg.receiver_release = Some(RELEASE);
        Ok(Self {
            doc,
            crossing,
            west,
            east: Stream::new(cfg),
            prior_receiver: Vec::new(),
            next: 0,
        })
    }

    fn done(&self) -> bool {
        self.crossing.ledger.arrived.len() == self.crossing.trips.len()
    }

    /// Rebuild public section ownership from exact body positions. No
    /// neighbor cache or saved display coordinate drives the next movement.
    fn reservations(&self) -> Result<(Vec<Value>, Vec<usize>), String> {
        let mut claims = Vec::new();
        let mut occupants = Vec::new();
        let mut add = |v: &Value| {
            claims.push(
                json!({"slot":v["slot"],"id":v["id"],"section":v["section"],"held":v["held"]}),
            );
        };
        let net = &self.crossing.net;
        for pose in self.east.state.poses(&self.east.cfg) {
            let mut row = records::vehicle(&self.doc, &self.east.cfg, &pose)?;
            let x = row["x"].as_f64().ok_or("Missing front")?;
            if records::occupied(&pose).contains(&2)
                && receiver::occupies(x, self.east.cfg.requests[pose.slot].length)
            {
                occupants.push(pose.slot);
            }
            locate(net, &mut row, "east", &net.east, &EAST_ENDS)?;
            add(&row);
        }
        for local in &self.crossing.local {
            for pose in local.stream.state.poses(&local.stream.cfg) {
                add(&local.vehicle(net, &pose)?);
            }
        }
        let west = self.west.state.poses(&self.west.cfg);
        if self.next <= WEST_OPEN
            && (self.west.state.completed != 0 || west.iter().any(|p| p.x > f64::from(WEST_GATE)))
        {
            return Err("Vehicle past closed west gate".into());
        }
        for mut row in west::vehicles(&self.west.cfg, &west)? {
            locate(net, &mut row, "west", &net.west, &WEST_ENDS)?;
            add(&row);
        }
        Ok((claims, occupants))
    }

    fn image(&self) -> Result<Value, String> {
        let (claims, occupants) = self.reservations()?;
        if occupants != self.prior_receiver {
            return Err("Invalid receiver state".into());
        }
        let ledger = &self.crossing.ledger;
        let mut accounts = Vec::new();
        for t in &self.crossing.trips {
            let slot = number(&t["slot"])?;
            accounts.push(
                json!({"slot":slot,"id":t["id"],"exit_step":ledger.arrived.get(&slot),
                "waiting":ledger.waiting.get(&slot).copied().unwrap_or(0)}),
            );
        }
        let locals: Vec<_> = self
            .crossing
            .local
            .iter()
            .map(|l| l.stream.checkpoint())
            .collect();
        Ok(json!({
            "model":"native-corridor-v1","seed":42,"after":self.next-1,"steps_per_tick":STEPS,
            "commands":[{"step":WEST_OPEN,"open":"west"},{"step":RELEASE,"open":"east"}],
            "layout_sha256":digest(&self.crossing.net.layout)?,"demand":self.crossing.trips,
            "east":self.east.checkpoint(),"west":self.west.checkpoint(),"local":locals,
            "claims":claims,"receiver":occupants,"accounts":accounts
        }))
    }

    fn restore(saved: &Value) -> Result<Self, String> {
        let mut run = Self::new()?;
        let after = number(&saved["after"])?;
        if after >= run.east.cfg.max_steps {
            return Err("Invalid checkpoint clock".into());
        }
        run.next = after + 1;
        run.east.load(after, &saved["east"])?;
        run.west.load(after, &saved["west"])?;
        for (i, l) in run.crossing.local.iter_mut().enumerate() {
            l.stream.load(after, &saved["local"][i])?;
        }
        let (claims, occupants) = run.reservations()?;
        run.prior_receiver = occupants;
        let ledger = &mut run.crossing.ledger;
        for row in claims {
            ledger.prior.insert(
                number(&row["slot"])?,
                row["section"].as_str().ok_or("Missing section")?.to_owned(),
            );
        }

        // Pending queues are in per-stream slots. Resolve them through
        // the trusted manifest before accepting the public trip ledger.
        let mut pending = BTreeSet::new();
        let mut progress = BTreeMap::new();
        for stream in std::iter::once(&run.east)
            .chain(std::iter::once(&run.west))
            .chain(run.crossing.local.iter().map(|l| &l.stream))
        {
            let poses = stream.state.poses(&stream.cfg);
            for r in &stream.cfg.requests {
                let front = poses.iter().find(|p| p.slot == r.slot).map(|p| p.x);
                progress.insert(r.id, (&stream.cfg, r, front));
            }
            let state = stream.checkpoint();
            for n in array(&state["pending"])? {
                pending.insert(stream.cfg.requests[number(n)?].id);
            }
        }
        for (i, trip) in run.crossing.trips.iter().enumerate() {
            let r = &saved["accounts"][i];
            let slot = number(&trip["slot"])?;
            let arrival = number(&trip["arrival"])?;
            let id: VehicleId = identity::read(&trip["id"])?;
            let queued = pending.contains(&id);
            let exit = if r["exit_step"].is_null() {
                None
            } else {
                Some(number(&r["exit_step"])?)
            };
            let active = ledger.prior.contains_key(&slot);
            let wait = number(&r["waiting"])?;
            let elapsed = exit
                .map_or(run.next, |n| n.saturating_add(1))
                .saturating_sub(arrival);
            if usize::from(queued) + usize::from(active) + usize::from(exit.is_some())
                != usize::from(arrival <= after)
                || wait > elapsed
                || (queued && wait != elapsed)
            {
                return Err("Invalid admission or waiting ledger".into());
            }
            if active || exit.is_some() {
                let &(cfg, r, front) = progress.get(&id).ok_or("Unknown account")?;
                let moving = u32::try_from(elapsed - wait).map_err(|_| "Invalid travel time")?;
                let distance = front.unwrap_or(cfg.end + r.length);
                let n = f64::from(moving);
                // Even uninterrupted acceleration cannot exceed this bound.
                let reach = n * r.top.min(cfg.accel * (n + 1.0) / 2.0);
                if moving == 0 || distance > reach + cfg.epsilon {
                    return Err("Impossible trip duration or waiting time".into());
                }
                let gate = if matches!(cfg.policy, crate::merge::Policy::West { .. }) {
                    Some((WEST_OPEN, f64::from(WEST_GATE)))
                } else {
                    cfg.receiver_release
                        .filter(|_| r.lane == 2 || r.lane == 3)
                        .map(|step| (step, f64::from(receiver::GATE)))
                };
                if let Some((open, stop)) = gate {
                    let released =
                        u32::try_from(exit.unwrap_or(after).saturating_add(1).saturating_sub(open))
                            .map_err(|_| "Invalid gate timing")?;
                    if distance > stop + f64::from(released) * r.top + cfg.epsilon {
                        return Err("Travel past a closed gate".into());
                    }
                }
            }
            if wait > 0 {
                ledger.waiting.insert(slot, wait);
            }
            if let Some(end) = exit {
                if end > after || end < arrival || wait >= elapsed {
                    return Err("Invalid exit time".into());
                }
                ledger.arrived.insert(slot, end);
                ledger.prior.insert(
                    slot,
                    trip["destination"]
                        .as_str()
                        .ok_or("Missing destination")?
                        .to_owned(),
                );
            }
        }
        if run.done() || run.image()? != *saved {
            return Err("Inconsistent checkpoint state or model".into());
        }
        Ok(run)
    }
}

fn envelope(state: Value) -> Result<Value, String> {
    Ok(json!({"schema":SCHEMA,"sha256":digest(&state)?,"state":state}))
}

/// Step only to the requested commit. A drained run has no suffix to restore.
pub fn save(after: usize) -> Result<Value, String> {
    commute(1, None, Some(after), |_| Ok(()))?.ok_or_else(|| "Missing checkpoint".into())
}

fn decode(data: &[u8]) -> Result<Live, String> {
    let doc = input::parse(data)?;
    let mut canonical = serde_json::to_vec(&doc).map_err(|e| e.to_string())?;
    canonical.push(b'\n');
    if data != canonical {
        return Err("Expected a complete canonical checkpoint line".into());
    }
    if doc != envelope(doc["state"].clone())? {
        return Err("Invalid checkpoint format or checksum".into());
    }
    Live::restore(&doc["state"])
}

/// Emit only the new commits. A deliberate branch can postpone an
/// outstanding Oakland gate command, never rewrite a completed step.
pub fn resume(
    data: &[u8],
    delay: bool,
    mut emit: impl FnMut(Value) -> Result<(), String>,
) -> Result<(), String> {
    let mut run = decode(data)?;
    if delay {
        if run.next > RELEASE {
            return Err("Oakland gate already released".into());
        }
        run.east.cfg.receiver_release = Some(RELEASE + 1);
    }
    run.drive(1, None, |turn, _| emit(turn))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn encoded(value: &Value) -> Result<Vec<u8>, String> {
        let mut bytes = serde_json::to_vec(value).map_err(|e| e.to_string())?;
        bytes.push(b'\n');
        Ok(bytes)
    }

    #[test]
    fn no_recording_or_host_data_and_four_live_claims() -> Result<(), String> {
        let checkpoint = save(418)?;
        assert_eq!(checkpoint, save(418)?);
        let s = &checkpoint["state"];
        assert_eq!(s["after"], 418);
        let claims = array(&s["claims"])?;
        let truck = claims.iter().find(|r| r["slot"] == 101).ok_or("No truck")?;
        assert_eq!(array(&truck["held"])?.len(), 4);
        assert_eq!(
            s["west"]["cars"]
                .as_array()
                .ok_or("No west")?
                .iter()
                .find(|r| r["slot"] == 1)
                .ok_or("No changing truck")?["target"],
            3
        );
        let bytes = encoded(&checkpoint)?;
        assert!(bytes.len() < input::LIMIT);
        let text = std::str::from_utf8(&bytes).map_err(|e| e.to_string())?;
        for forbidden in [
            "session_id",
            "run_id",
            "timestamp",
            "worker_id",
            "viewport",
            "camera",
            "native_corridor_frame",
        ] {
            assert!(!text.contains(forbidden));
        }
        Ok(())
    }

    #[test]
    fn fail_before_emitting_for_invalid_checkpoint_or_late_change() -> Result<(), String> {
        let valid = save(418)?;
        let fail = |bytes: &[u8], delay: bool| {
            let mut count = 0;
            let result = resume(bytes, delay, |_| {
                count += 1;
                Ok(())
            });
            assert!(result.is_err());
            assert_eq!(count, 0);
        };
        let bytes = encoded(&valid)?;
        fail(&bytes[..bytes.len() - 1], false);
        fail(&bytes[..bytes.len() / 2], false);
        let mut bad = valid.clone();
        bad["state"]["after"] = json!(419);
        fail(&encoded(&bad)?, false);
        for (path, value) in [
            ("/commands/1/step", json!(981)),
            ("/layout_sha256", json!("wrong")),
            ("/demand/0/driver/id", json!("citizen_wrong")),
            ("/accounts/0/exit_step", json!(411)),
            ("/accounts/1/waiting", json!(500)),
            ("/receiver", json!([])),
            ("/claims/0/held", json!([])),
            ("/local/0/cars/0/speed", json!("7ff0000000000000")),
        ] {
            let mut state = valid["state"].clone();
            *state
                .pointer_mut(path)
                .ok_or_else(|| format!("Unknown {path}"))? = value;
            fail(&encoded(&envelope(state)?)?, false);
        }
        let late = save(1133)?;
        for (key, value) in [("exit_step", 12), ("exit_step", 979), ("waiting", 1010)] {
            let mut state = late["state"].clone();
            state["accounts"][0]["waiting"] = json!(0);
            state["accounts"][0][key] = json!(value);
            fail(&encoded(&envelope(state)?)?, false);
        }
        let mut state = valid["state"].clone();
        state["accounts"][1]["waiting"] = json!(419);
        fail(&encoded(&envelope(state)?)?, false);
        fail(&encoded(&save(RELEASE)?)?, true);
        assert!(save(1134).is_err());
        Ok(())
    }

    #[test]
    fn checkpoint_prefix_and_suffix_use_the_corridor_contract() -> Result<(), String> {
        let reference = super::super::run("held", 1)?
            .iter()
            .map(encoded)
            .collect::<Result<Vec<_>, _>>()?;
        let check = |step: usize, turn: Value| {
            assert_eq!(turn["tick"], step);
            if encoded(&turn)? != reference[step] {
                return Err(format!("Different turn bytes at step {step}"));
            }
            Ok(())
        };
        for workers in [1, 2] {
            let mut count = 0;
            let checkpoint = commute(workers, None, None, |turn| {
                check(count, turn)?;
                count += 1;
                Ok(())
            })?;
            assert!(checkpoint.is_none());
            assert_eq!(count, reference.len());
        }

        // Switch workers across pending admissions, ongoing changes, remaining
        // scheduled arrivals, occupied receivers and completed streams.
        let mut start = None;
        let mut next = 0;
        for (i, step) in [1, 74, 418, 738, 869, 980, 994, 1039, 1133]
            .into_iter()
            .enumerate()
        {
            let checkpoint = commute(2 - i % 2, start.as_deref(), Some(step), |turn| {
                check(next, turn)?;
                next += 1;
                Ok(())
            })?
            .ok_or("Missing checkpoint")?;
            assert_eq!(next, step + 1);
            let bytes = encoded(&checkpoint)?;
            if step == 418 {
                assert_eq!(bytes, encoded(&save(step)?)?);
                let mut suffix = next;
                resume(&bytes, false, |turn| {
                    check(suffix, turn)?;
                    suffix += 1;
                    Ok(())
                })?;
                assert_eq!(suffix, reference.len());
            }
            start = Some(bytes);
        }
        assert!(
            commute(1, start.as_deref(), None, |turn| {
                check(next, turn)?;
                next += 1;
                Ok(())
            })?
            .is_none()
        );
        assert_eq!(next, reference.len());
        Ok(())
    }

    #[test]
    fn invalid_requests_and_cancelled_output_stop_immediately() -> Result<(), String> {
        let start = encoded(&save(1)?)?;
        for (workers, data, stop) in [
            (0, None, None),
            (3, None, None),
            (2, Some(&start[..start.len() - 1]), None),
            (1, Some(&start[..]), Some(1)),
            (2, None, Some(1134)),
            (1, None, Some(usize::MAX)),
        ] {
            let mut count = 0;
            assert!(
                commute(workers, data, stop, |_| {
                    count += 1;
                    Ok(())
                })
                .is_err()
            );
            assert_eq!(count, 0);
        }
        for workers in [1, 2] {
            let mut count = 0;
            let result = commute(workers, None, Some(418), |_| {
                count += 1;
                Err("output failed".into())
            });
            assert_eq!(result, Err("output failed".into()));
            assert_eq!(count, 1);
        }
        Ok(())
    }
}
