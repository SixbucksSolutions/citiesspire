//! Incremental, isolated passing approaches with bounded worker output.
use super::{
    Config, Experiment,
    motion::MotionState,
    records::{occupied, rounded},
};
use crate::identity::entity_id;
use serde_json::{Value, json};
use std::sync::mpsc::{Receiver, sync_channel};

/// Fixed movement steps per drained demand wave.
pub const WAVE: usize = 480;

struct Approach {
    cfg: Config,
    motion: MotionState,
    wave: usize,
    open: usize,
}

impl Approach {
    fn new(seed: i64, wave: usize, direction: &str, open: usize) -> Result<Self, String> {
        let mut cfg = Experiment::Passing.config(seed, true)?;
        for request in &mut cfg.requests {
            request.id = entity_id(
                seed,
                "replay-approaches",
                "vehicle",
                &json!([wave, direction, request.slot]),
            )?;
        }
        let motion = MotionState::new(&cfg);
        Ok(Self {
            cfg,
            motion,
            wave,
            open,
        })
    }

    fn advance(&mut self, step: usize) -> Result<Value, String> {
        let frame = self.motion.advance(&self.cfg, step, self.open)?;
        let identity = |r: &super::Request| {
            let created = self.wave * WAVE + r.arrival;
            json!({"id":r.id, "slot":r.slot, "kind":r.kind,
                   "created_tick":created/12, "created_substep":created%12})
        };
        let arrivals: Vec<_> = self
            .cfg
            .requests
            .iter()
            .filter(|r| r.arrival == step)
            .map(identity)
            .collect();
        let vehicles = frame
            .vehicles
            .iter()
            .map(|p| {
                let r = &self.cfg.requests[p.slot];
                let mut row = identity(r);
                row["x"] = json!(rounded(p.x)?);
                row["y"] = json!(rounded(p.y)?);
                row["length"] = json!(r.length);
                row["speed"] = json!(rounded(p.speed)?);
                row["lane"] = json!(p.lane);
                row["lanes"] = json!(occupied(p));
                row["target"] = json!(p.target);
                row["stopped"] = json!(p.speed <= 0.0);
                Ok(row)
            })
            .collect::<Result<Vec<_>, String>>()?;
        if step == WAVE - 1
            && (self.motion.completed != self.cfg.requests.len()
                || !vehicles.is_empty()
                || frame.offmap != 0)
        {
            return Err("Stream wave did not fully drain".into());
        }
        let stopped = frame.vehicles.iter().filter(|p| p.speed <= 0.0).count();
        Ok(json!({
            "vehicles":vehicles, "arrivals":arrivals, "events":frame.events,
            "counts":{"completed":self.motion.completed, "queued":frame.offmap+stopped,"offmap":frame.offmap},
            "gate_open":step>=self.open
        }))
    }
}

fn row(seed: i64, step: usize, east: Value, west: Value) -> Value {
    // Like pass_frame, the turn header indexes movement steps. Entity
    // creation uses the city clock (12 movement steps per city tick).
    let mut result = json!({
        "schema":"citiesspire.turn.v2","scenario":"stream_replay","event":"stream_frame",
        "seed":seed,"tick":step,"substep":step%12,"case":{},"road_ids":{},
        "state":{"sample":{"step":step,"city_tick":step/12,"substep":step%12,
            "wave":step/WAVE,"local_step":step%WAVE,"east":east,"west":west}}
    });
    if step == 0 {
        result["setup"] = json!({
            "scenario":"stream_replay", "steps_per_tick":12,
            "inputs":{"model":"stream-replay-v1", "motion":"passing-lane-v001",
                "steps_per_wave":WAVE, "directions":["east","west"],
                "trips_per_direction":5,"default_open_step":230,
                "header_tick":"movement_step","created_tick":"city_tick"}
        });
    }
    result
}

fn produce(
    seed: i64,
    waves: usize,
    command_wave: usize,
    open_step: usize,
    direction: &str,
    send: impl Fn(Value) -> bool,
) -> Result<(), String> {
    for wave in 0..waves {
        let open = if direction == "east" && wave == command_wave {
            open_step
        } else {
            230
        };
        let mut approach = Approach::new(seed, wave, direction, open)?;
        for step in 0..WAVE {
            if !send(approach.advance(step)?) {
                return Ok(());
            }
        }
    }
    Ok(())
}

fn receive(receiver: &Receiver<Result<Value, String>>) -> Result<Value, String> {
    receiver
        .recv()
        .map_err(|_| "Stream worker stopped".to_owned())?
}

/// Emit each committed movement step without retaining recording history.
/// Two workers own independent directions; channel capacity bounds lookahead.
pub fn run(
    seed: i64,
    waves: usize,
    command_wave: usize,
    open_step: usize,
    workers: usize,
    mut emit: impl FnMut(Value) -> Result<(), String>,
) -> Result<(), String> {
    if !(1..=4096).contains(&waves)
        || command_wave >= waves
        || ![230, 231].contains(&open_step)
        || ![1, 2].contains(&workers)
    {
        return Err("Invalid stream waves, command wave, gate step or worker count".into());
    }
    if workers == 1 {
        for wave in 0..waves {
            let mut east = Approach::new(
                seed,
                wave,
                "east",
                if wave == command_wave { open_step } else { 230 },
            )?;
            let mut west = Approach::new(seed, wave, "west", 230)?;
            for step in 0..WAVE {
                emit(row(
                    seed,
                    wave * WAVE + step,
                    east.advance(step)?,
                    west.advance(step)?,
                ))?;
            }
        }
        return Ok(());
    }
    std::thread::scope(|scope| {
        let (west_tx, west_rx) = sync_channel(1);
        let (east_tx, east_rx) = sync_channel(1);
        // Reverse dispatch relative to deterministic east-before-west commit.
        let west = scope.spawn(move || {
            let result = produce(seed, waves, command_wave, open_step, "west", |value| {
                west_tx.send(Ok(value)).is_ok()
            });
            if let Err(error) = result {
                let _ = west_tx.send(Err(error));
            }
        });
        let east = scope.spawn(move || {
            let result = produce(seed, waves, command_wave, open_step, "east", |value| {
                east_tx.send(Ok(value)).is_ok()
            });
            if let Err(error) = result {
                let _ = east_tx.send(Err(error));
            }
        });
        let result = (|| {
            for step in 0..waves * WAVE {
                emit(row(seed, step, receive(&east_rx)?, receive(&west_rx)?))?;
            }
            Ok(())
        })();
        // Drop both receivers before joining, including on writer cancellation.
        drop(east_rx);
        drop(west_rx);
        east.join()
            .map_err(|_| "East stream worker panicked".to_owned())?;
        west.join()
            .map_err(|_| "West stream worker panicked".to_owned())?;
        result
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn collect(open: usize, workers: usize) -> Result<Vec<Value>, String> {
        let mut rows = Vec::new();
        run(42, 2, 1, open, workers, |row| {
            rows.push(row);
            Ok(())
        })?;
        Ok(rows)
    }

    #[test]
    fn workers_replay_and_command_changes_real_motion_only_when_due() -> Result<(), String> {
        let base = collect(230, 1)?;
        let changed = collect(231, 2)?;
        assert_eq!(changed, collect(231, 1)?);
        let activation = WAVE + 230;
        assert_eq!(&base[..activation], &changed[..activation]);
        assert_ne!(
            base[activation]["state"]["sample"]["east"]["vehicles"],
            changed[activation]["state"]["sample"]["east"]["vehicles"]
        );
        for (a, b) in base.iter().zip(&changed) {
            assert_eq!(a["state"]["sample"]["west"], b["state"]["sample"]["west"]);
            let sample = &a["state"]["sample"];
            for direction in ["east", "west"] {
                for trip in sample[direction]["arrivals"]
                    .as_array()
                    .ok_or("Missing arrivals")?
                {
                    assert_eq!(trip["created_tick"], sample["city_tick"]);
                    assert_eq!(trip["created_substep"], a["substep"]);
                }
            }
        }
        for step in [WAVE - 1, 2 * WAVE - 1] {
            for direction in ["east", "west"] {
                let state = &changed[step]["state"]["sample"][direction];
                assert_eq!(state["counts"]["completed"], 5);
                assert_eq!(state["vehicles"], json!([]));
            }
        }
        let first = &base[0]["state"]["sample"]["east"]["vehicles"][0]["id"];
        let second = &base[WAVE]["state"]["sample"]["east"]["vehicles"][0]["id"];
        assert_ne!(first, second);
        assert_eq!(
            *second,
            entity_id(42, "replay-approaches", "vehicle", &json!([1, "east", 1]))?
        );
        Ok(())
    }

    #[test]
    fn incremental_frames_match_existing_passing_motion() -> Result<(), String> {
        let cfg = Experiment::Passing.config(42, true)?;
        let expected = super::super::motion::run(&cfg)?;
        let mut state = MotionState::new(&cfg);
        for old in expected {
            let new = state.advance(&cfg, old.step, 230)?;
            assert_eq!(new.events, old.events);
            assert_eq!(new.offmap, old.offmap);
            assert_eq!(new.vehicles.len(), old.vehicles.len());
            for (a, b) in new.vehicles.iter().zip(&old.vehicles) {
                assert_eq!(
                    (
                        a.slot,
                        a.lane,
                        a.target,
                        a.x.to_bits(),
                        a.y.to_bits(),
                        a.speed.to_bits()
                    ),
                    (
                        b.slot,
                        b.lane,
                        b.target,
                        b.x.to_bits(),
                        b.y.to_bits(),
                        b.speed.to_bits()
                    )
                );
            }
        }
        Ok(())
    }

    #[test]
    fn validates_bounds_and_cancels_bounded_workers() {
        for (waves, command, open, workers) in [
            (0, 0, 230, 1),
            (4097, 0, 230, 1),
            (1, 1, 230, 1),
            (1, 0, 229, 1),
            (1, 0, 230, 3),
        ] {
            assert!(
                run(42, waves, command, open, workers, |_| panic!(
                    "invalid input emitted"
                ))
                .is_err()
            );
        }
        for workers in [1, 2] {
            let mut count = 0;
            let error = run(42, 4096, 4095, 231, workers, |_| {
                count += 1;
                Err("cancelled".into())
            });
            assert_eq!(count, 1);
            assert_eq!(error, Err("cancelled".into()));
        }
    }
}
