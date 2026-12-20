//! Diversion records fold actual entry events independently of selected plans.
use super::records::{occupied, rounded};
use super::routing::SLOTS;
use super::{Config, Frame, Pose};
use serde_json::{Value, json};

pub(super) fn vehicle(cfg: &Config, p: &Pose) -> Result<Value, String> {
    let r = cfg.requests.get(p.slot).ok_or("Unknown routing pose")?;
    let slot = SLOTS.get(p.slot).ok_or("Unknown public routing slot")?;
    Ok(
        json!({"slot":slot,"id":r.id,"kind":r.kind,"x":rounded(p.x)?,
        "y":rounded(p.y)?,"speed":rounded(p.speed)?,"length":r.length,
        "lane":p.lane,"target":p.target,"lanes":occupied(p),"stopped":p.speed <= 0.0}),
    )
}

fn increment(row: &mut Value, key: &str) {
    row[key] = json!(row[key].as_u64().unwrap_or(0) + 1);
}

pub(super) fn project(
    mut setup: Value,
    cfg: &Config,
    frames: &[Frame],
) -> Result<Vec<Value>, String> {
    let end = frames.last().ok_or("No committed diversion frames")?.step;
    if cfg.requests.len() != SLOTS.len() {
        return Err("Expected two diversion requests".into());
    }
    setup["duration"] = json!(end);
    let rate = super::number(&setup["steps_per_tick"])?;
    if rate == 0 {
        return Err("Zero diversion clock rate".into());
    }
    let origin = super::number(&setup["inputs"]["first_tick"])?;
    let open = super::number(&setup["inputs"]["open_step"])?;
    let bans = setup["inputs"]["blocked_movements"]
        .as_array()
        .ok_or("Missing blocked movements")?;
    let close = if bans.is_empty() {
        None
    } else {
        Some(super::number(&setup["inputs"]["close_step"])?)
    };
    let report = if bans.is_empty() {
        None
    } else {
        Some(
            super::number(&setup["inputs"]["warn_after_tick"])?
                .checked_add(1)
                .and_then(|tick| tick.checked_sub(origin))
                .and_then(|tick| tick.checked_mul(rate))
                .ok_or("Invalid diversion warning clock")?,
        )
    };
    let ban_count = bans.len();
    let mut trips: Vec<_> = cfg
        .requests
        .iter()
        .enumerate()
        .map(|(i, r)| {
            json!({"slot":SLOTS[i],"id":r.id,"status":"unfinished","travel":null,
            "brake_events":0,"waiting":0,"required":0,"optional":0})
        })
        .collect();
    let mut history = vec![Vec::<Value>::new(); trips.len()];
    let mut entered = vec![false; trips.len()];
    let mut route = json!("freeway");
    let mut peak = 0;
    let mut result = Vec::with_capacity(frames.len());
    for frame in frames {
        let mut rows = Vec::new();
        for p in &frame.vehicles {
            rows.push(vehicle(cfg, p)?);
            entered[p.slot] = true;
            if p.speed <= 0.0 {
                increment(&mut trips[p.slot], "waiting");
            }
        }
        for event in &frame.events {
            let public = super::number(&event["slot"])?;
            let slot = SLOTS
                .iter()
                .position(|s| *s == public)
                .ok_or("Unknown diversion event slot")?;
            let trip = &mut trips[slot];
            match event["event"].as_str() {
                Some("enter") => {
                    if !event["segment"].is_string() {
                        return Err("Missing entered segment".into());
                    }
                    entered[slot] = true;
                    history[slot].push(event["segment"].clone());
                }
                Some("plan") if slot == 1 => {
                    route = match event["path"].as_array() {
                        Some(path) if !path.is_empty() => {
                            path.get(2).ok_or("Short diversion path")?.clone()
                        }
                        _ => json!("none"),
                    };
                }
                Some("start") => {
                    let reason = event["reason"]
                        .as_str()
                        .ok_or("Missing diversion change reason")?;
                    if !matches!(reason, "required" | "optional") {
                        return Err("Unknown diversion change reason".into());
                    }
                    increment(trip, reason);
                }
                Some("brake") => increment(trip, "brake_events"),
                Some("complete" | "no_route") => {
                    trip["status"] = json!(if event["event"] == "complete" {
                        "completed"
                    } else {
                        "unserved"
                    });
                    trip["resolved_step"] = json!(frame.step);
                    if event["event"] == "complete" {
                        trip["travel"] = json!(
                            frame
                                .step
                                .checked_sub(cfg.requests[slot].arrival)
                                .and_then(|n| n.checked_add(1))
                                .ok_or("Completion before arrival")?
                        );
                    }
                }
                _ => {}
            }
        }
        for (slot, trip) in trips.iter_mut().enumerate() {
            if cfg.requests[slot].arrival <= frame.step
                && !entered[slot]
                && trip["status"] == "unfinished"
            {
                increment(trip, "waiting");
            }
        }
        let completed = trips.iter().filter(|t| t["status"] == "completed").count();
        let unserved = trips.iter().filter(|t| t["status"] == "unserved").count();
        let requested = cfg
            .requests
            .iter()
            .filter(|r| r.arrival <= frame.step)
            .count();
        let unfinished = requested
            .checked_sub(completed + unserved)
            .ok_or("Resolved before arrival")?;
        let queued = frame.offmap + frame.vehicles.iter().filter(|p| p.speed <= 0.0).count();
        peak = peak.max(queued);
        let mut counts = json!({"requested":requested,"completed":completed,"unserved":unserved,
            "unfinished":unfinished,"queued":queued,"offmap":frame.offmap,"peak":peak});
        for key in ["brake_events", "required", "optional", "waiting"] {
            counts[key] = json!(
                trips
                    .iter()
                    .map(|t| t[key].as_u64().unwrap_or(0))
                    .sum::<u64>()
            );
        }
        let status = if trips[1]["status"] != "unfinished" {
            trips[1]["status"].clone()
        } else {
            json!(
                frame
                    .vehicles
                    .iter()
                    .find(|p| p.slot == 1)
                    .map_or("pending", |p| if p.speed <= 0.0 {
                        "waiting"
                    } else {
                        "moving"
                    })
            )
        };
        let mut sample = json!({"step":frame.step,"vehicles":rows,"events":frame.events,"counts":counts,
            "substep":frame.step % rate,"city_tick":origin + frame.step / rate,
            "history":history[1],"status":status,"route":route,
            "closed":if close.is_some_and(|s| frame.step >= s) {ban_count} else {0},
            "informed":report.is_some_and(|s| frame.step >= s),"gate_open":frame.step >= open});
        if frame.step == end {
            for (slot, trip) in trips.iter_mut().enumerate() {
                if trip["resolved_step"].is_null() {
                    return Err("Unresolved diversion outcome".into());
                }
                trip["history"] = json!(history[slot]);
            }
            sample["outcomes"] = json!(trips);
        }
        let mut row = json!({"schema":"citiesspire.turn.v2","seed":42,"scenario":"integrated_diversion",
            "event":"diversion_frame","tick":frame.step,"substep":frame.step % rate,
            "case":{},"state":{"sample":sample},"road_ids":{}});
        if result.is_empty() {
            row["setup"] = setup.clone();
        }
        result.push(row);
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actual_entries_survive_failed_plan_without_inventing_travel() -> Result<(), String> {
        let doc = serde_json::from_slice(include_bytes!(
            "../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))
        .map_err(|e| e.to_string())?;
        let mut cfg = Config::load(&doc)?;
        cfg.requests.truncate(2);
        for r in &mut cfg.requests {
            r.arrival = 0;
        }
        let pose = Pose {
            slot: 1,
            lane: 1,
            target: None,
            x: 29.123456789,
            y: 0.0,
            speed: 0.0,
        };
        let at = vehicle(&cfg, &pose)?;
        assert_eq!(at["slot"], SLOTS[1]);
        assert_eq!(at["x"], json!(29.1234568));
        let frames = vec![
            Frame {
                test: None,
                step: 0,
                vehicles: vec![pose],
                events: vec![
                    json!({"event":"enter","slot":SLOTS[0],"segment":"us101"}),
                    json!({"event":"enter","slot":SLOTS[1],"segment":"us101"}),
                    json!({"event":"plan","slot":SLOTS[1],"path":["us101","junction","surface","receiver"]}),
                    json!({"event":"brake","slot":SLOTS[1]}),
                ],
                offmap: 0,
                braking: vec![1],
            },
            Frame {
                test: None,
                step: 1,
                vehicles: vec![],
                events: vec![
                    json!({"event":"plan","slot":SLOTS[1],"path":null}),
                    json!({"event":"complete","slot":SLOTS[0]}),
                    json!({"event":"no_route","slot":SLOTS[1],"at":at}),
                ],
                offmap: 0,
                braking: vec![],
            },
        ];
        let setup = json!({"scenario":"integrated_diversion","steps_per_tick":12,
            "inputs":{"first_tick":10,"open_step":1,"close_step":1,
                "warn_after_tick":10,"blocked_movements":[["us101","junction","freeway"]]}});
        let result = project(setup, &cfg, &frames)?;
        assert_eq!(result[0]["setup"]["duration"], 1);
        let first = &result[0]["state"]["sample"];
        assert_eq!(first["route"], "surface");
        assert_eq!(first["history"], json!(["us101"]));
        assert_eq!(first["counts"]["brake_events"], 1);
        assert_eq!(first["counts"]["waiting"], 1);
        let last = &result[1]["state"]["sample"];
        assert_eq!(last["status"], "unserved");
        assert_eq!(last["route"], "none");
        assert_eq!(last["outcomes"][0]["travel"], 2);
        assert!(last["outcomes"][1]["travel"].is_null());
        assert_eq!(last["outcomes"][1]["history"], json!(["us101"]));
        assert_eq!(last["outcomes"][1]["resolved_step"], 1);
        assert_eq!(last["counts"]["unfinished"], 0);
        assert_eq!(last["closed"], 1);
        assert_eq!(last["informed"], false);
        assert_eq!(last["gate_open"], true);
        assert!(result[1].get("setup").is_none());
        Ok(())
    }
}
