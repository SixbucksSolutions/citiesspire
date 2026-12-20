//! Standalone native westbound corridor motion matching the accepted #0065 deck.
use super::motion::MotionState;
use super::policies::{Policy, WEST_SLOT_BASE};
use super::records::{occupied, rounded};
use super::{Config, Request};
use crate::identity::entity_id;
use serde_json::{Value, json};

const SEED: i64 = 42;
const WORLD: &str = "two-way-bridge-v001";
const CHANGE_AT: f64 = 710.0;
const LENGTH: f64 = 1500.0;
const MAX_STEPS: usize = 2401;
const TRUCK_LOCAL: usize = 1;

/// Arrival step and source diagram lane for each local westbound trip (`0..12`).
pub(super) const ARRIVALS: [(usize, u8); 12] = [
    (0, 1),
    (0, 4),
    (0, 2),
    (0, 3),
    (0, 5),
    (1, 2),
    (72, 4),
    (148, 5),
    (190, 1),
    (300, 3),
    (320, 2),
    (362, 4),
];

pub(super) fn config(destination: u8) -> Result<Config, String> {
    if !matches!(destination, 3 | 5) {
        return Err("Expected a lane adjacent to the westbound truck".into());
    }
    let mut requests = Vec::with_capacity(ARRIVALS.len());
    for (local, (arrival, lane)) in ARRIVALS.into_iter().enumerate() {
        let (kind, length, top) = if local == TRUCK_LOCAL {
            ("truck", 24.0, 1.8)
        } else {
            ("car", 14.0, 3.5)
        };
        requests.push(Request {
            slot: local,
            arrival,
            lane,
            length,
            top,
            id: entity_id(SEED, WORLD, "vehicle", &json!(["west", local]))?,
            kind: kind.to_owned(),
        });
    }
    Ok(Config {
        receiver_release: None,
        policy: Policy::West { destination },
        requests,
        gap: 7.0,
        accel: 0.12,
        brake: 0.32,
        braking_delta: 0.025,
        epsilon: 1e-9,
        change: 72.0,
        merge_start: CHANGE_AT,
        merge_end: 0.0,
        end: LENGTH,
        lane_y: [0.0, 24.0, 48.0],
        max_steps: MAX_STEPS,
    })
}

pub(super) fn vehicles(cfg: &Config, poses: &[super::Pose]) -> Result<Vec<Value>, String> {
    poses
        .iter()
        .map(|pose| {
            let request = cfg
                .requests
                .get(pose.slot)
                .ok_or("Unknown westbound vehicle slot")?;
            Ok(json!({
                "slot": WEST_SLOT_BASE + pose.slot,
                "id": request.id,
                "kind": request.kind,
                "x": rounded(pose.x)?,
                "y": rounded(pose.y)?,
                "speed": rounded(pose.speed)?,
                "length": request.length,
                "lane": pose.lane,
                "target": pose.target,
                "lanes": occupied(pose),
                "stopped": pose.speed <= 0.0,
            }))
        })
        .collect()
}
pub(super) fn project(cfg: &Config, frame: super::Frame) -> Result<Value, String> {
    let vehicles = vehicles(cfg, &frame.vehicles)?;
    Ok(json!({
        "vehicles": vehicles,
        "events": frame.events,
        "offmap": frame.offmap,
    }))
}

pub(super) fn run(destination: u8, release: usize) -> Result<Vec<Value>, String> {
    let cfg = config(destination)?;
    let mut state = MotionState::new(&cfg);
    let mut frames = Vec::new();
    for step in 0..cfg.max_steps {
        let frame = state.advance(&cfg, step, release)?;
        frames.push(project(&cfg, frame)?);
        if state.completed == cfg.requests.len() {
            return Ok(frames);
        }
    }
    Err("Westbound corridor did not drain within max_steps".into())
}

#[cfg(test)]
mod tests {
    use super::super::policies::WEST_GATE;
    use super::*;

    #[test]
    fn west_drains_respects_gate_and_moves_only_truck() -> Result<(), String> {
        let held = run(3, 800)?;
        assert_eq!(held, run(3, 800)?);
        let open = run(3, 0)?;
        assert!(open.len() < held.len());
        assert!(held.len() <= MAX_STEPS);

        let initial = held[0]["vehicles"]
            .as_array()
            .ok_or("Missing initial vehicles")?;
        assert_eq!(initial.len(), 5);
        assert_eq!(initial[4]["slot"], 104);
        assert_eq!(initial[4]["lane"], 5);
        assert_eq!(initial[4]["y"], json!(96.0));

        let mut completed = Vec::new();
        let mut truck_started = false;
        let mut truck_finished = false;
        let mut past_length = false;
        for (step, frame) in held.iter().enumerate() {
            let vehicles = frame["vehicles"].as_array().ok_or("Missing vehicles")?;
            for row in vehicles {
                let x = row["x"].as_f64().ok_or("Missing x")?;
                if step < 800 {
                    assert!(x <= f64::from(WEST_GATE));
                }
                if x > LENGTH {
                    past_length = true;
                }
            }
            for event in frame["events"].as_array().ok_or("Missing events")? {
                match event["event"].as_str() {
                    Some("start") => {
                        assert_eq!(event["slot"], 101);
                        assert_eq!(event["source"], 4);
                        assert_eq!(event["target"], 3);
                        assert_eq!(event["reason"], "required");
                        let truck = vehicles
                            .iter()
                            .find(|v| v["slot"] == 101)
                            .ok_or("Missing truck on start")?;
                        assert!(truck["x"].as_f64().ok_or("Missing truck x")? >= CHANGE_AT);
                        truck_started = true;
                    }
                    Some("finish") => {
                        assert_eq!(event["slot"], 101);
                        assert_eq!(event["source"], 4);
                        assert_eq!(event["target"], 3);
                        truck_finished = true;
                    }
                    Some("complete") => {
                        let slot = event["slot"]
                            .as_u64()
                            .and_then(|v| usize::try_from(v).ok())
                            .ok_or("Invalid completed slot")?;
                        completed.push(slot);
                    }
                    _ => {}
                }
            }
        }
        completed.sort_unstable();
        assert_eq!(completed, (100..112).collect::<Vec<_>>());
        assert!(truck_started && truck_finished && past_length);

        let last = held.last().ok_or("Missing final frame")?;
        assert_eq!(last["vehicles"], json!([]));
        assert_eq!(last["offmap"], 0);
        Ok(())
    }

    #[test]
    fn rejects_invalid_destination_and_unreleased_gate() {
        assert!(run(0, 800).is_err());
        assert!(run(1, 800).is_err());
        assert!(run(6, 800).is_err());
        assert!(run(3, MAX_STEPS).is_err());
    }
}
