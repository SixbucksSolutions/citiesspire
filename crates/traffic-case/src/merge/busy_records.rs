//! Busy-merge demand and canonical projection reuse the accepted weave rules.
use super::policies::{Experiment, FORK, STEPS, last_start};
use super::{Config, Frame, Request, policy_records};
use crate::identity::{LaneId, VehicleId};
use serde_json::{Value, json};

const WORLD: &str = "busy-merge-v001";

pub(super) fn config(seed: i64) -> Result<Config, String> {
    let mut cfg = Experiment::Weave.config(seed, false)?;
    for j in 0..27 {
        let slot = j + 3;
        let truck = j % 9 == 4;
        cfg.requests.push(Request {
            slot,
            arrival: 125 + 3 * j,
            lane: [3, 3, 2, 3, 1, 3][j % 6],
            length: if truck { 24.0 } else { 14.0 },
            top: if truck { 1.8 } else { 3.5 },
            kind: if truck { "truck" } else { "car" }.into(),
            id: VehicleId::create(seed, WORLD, &json!(slot))?,
        });
    }
    Ok(cfg)
}

fn setup(seed: i64, cfg: &Config, duration: usize) -> Result<Value, String> {
    let demand: Vec<_> = cfg
        .requests
        .iter()
        .map(|r| {
            json!({"slot":r.slot,"id":r.id,"arrival":r.arrival,"lane":r.lane,
            "kind":r.kind,"type":"vehicle","created_tick":r.arrival/STEPS,
            "created_substep":r.arrival%STEPS,
            "route":if r.slot==0 || r.lane!=1 {"exit"} else {"through"}})
        })
        .collect();
    let lanes = (1..=3)
        .zip(["through", "exit", "ramp"])
        .map(|(lane, role)| {
            Ok(
                json!({"lane":lane,"role":role,"type":"lane","created_tick":0,
            "created_substep":0,"id":LaneId::create(seed,"exit_weave",&json!(lane))?}),
            )
        })
        .collect::<Result<Vec<Value>, String>>()?;
    Ok(
        json!({"scenario":"busy_merge","duration":duration,"steps_per_tick":STEPS,
        "demand":demand,"layout":{"length":650,"fork":FORK,
            "merge_end":350,"last_start":last_start(cfg,&cfg.requests[0]),"lanes":lanes},
        "inputs":{"model":WORLD,"gap":cfg.gap,"brake_limit":cfg.brake,
            "acceleration":cfg.accel,"change_distance":cfg.change,"rear_exit":true,
            "ramp_start":55}}),
    )
}

pub(super) fn project(seed: i64, cfg: &Config, frames: &[Frame]) -> Result<Vec<Value>, String> {
    let arrivals: Vec<_> = cfg.requests.iter().map(|r| r.arrival).collect();
    let mut samples = policy_records::side(cfg, frames, &arrivals, true, 0, f64::from(FORK))?;
    let setup = setup(seed, cfg, frames.last().ok_or("Empty busy frames")?.step)?;
    let mut turns = Vec::new();
    for (frame, sample) in frames.iter().zip(&mut samples) {
        let object = sample.as_object_mut().ok_or("Missing busy sample")?;
        object.remove("driver");
        object.insert("substep".into(), json!(frame.step % STEPS));
        if let Some(decision) = &frame.test {
            object.insert("decision".into(), decision.clone());
        }
        let mut turn = json!({"schema":"citiesspire.turn.v2","seed":seed,
            "scenario":"busy_merge","event":"busy_frame","tick":frame.step,
            "substep":frame.step%STEPS,"case":{},"state":{"sample":sample},"road_ids":{}});
        if turns.is_empty() {
            turn["setup"] = setup.clone();
        }
        turns.push(turn);
    }
    Ok(turns)
}

#[cfg(test)]
mod tests {
    use super::super::motion;
    use super::*;

    #[test]
    fn busy_demand_drains_with_all_routes_and_replays() -> Result<(), String> {
        let cfg = config(42)?;
        assert_eq!(cfg.requests.len(), 30);
        assert_eq!(cfg.requests.iter().filter(|r| r.lane == 3).count(), 19);
        let frames = motion::run(&cfg)?;
        let turns = project(42, &cfg, &frames)?;
        assert_eq!(turns, project(42, &cfg, &motion::run(&cfg)?)?);
        assert_eq!(turns.len(), 764);
        assert_eq!(turns[0]["setup"]["duration"], 763);
        let sample = &turns.last().ok_or("Missing busy turn")?["state"]["sample"];
        assert_eq!(sample["counts"]["completed"], 30);
        for trip in sample["outcomes"].as_array().ok_or("Missing busy ledger")? {
            assert_eq!(trip["status"], "completed");
            let slot = trip["slot"]
                .as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or("Missing slot")?;
            assert_eq!(
                trip["branch"],
                if slot == 0 || cfg.requests[slot].lane != 1 {
                    "exit"
                } else {
                    "through"
                }
            );
        }
        assert!(turns[239]["state"]["sample"].get("driver").is_none());
        assert!(turns[1].get("setup").is_none());
        Ok(())
    }
}
