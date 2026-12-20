//! Canonical east-crossing records derived only from committed motion frames.
use super::{Config, Frame, Pose, receiver};
use serde_json::{Value, json};

pub(super) fn rounded(value: f64) -> Result<f64, String> {
    if !value.is_finite() {
        return Err("Nonfinite merge coordinate".into());
    }
    format!("{value:.7}")
        .parse()
        .map_err(|_| "Invalid merge coordinate".into())
}

pub(super) fn occupied(pose: &Pose) -> Vec<u8> {
    pose.target
        .map_or_else(|| vec![pose.lane], |target| vec![pose.lane, target])
}

fn lane_id(segment: &Value, lane: u8) -> Result<Value, String> {
    segment["lanes"]
        .as_array()
        .ok_or("Missing segment lanes")?
        .iter()
        .find(|row| row["lane"] == lane)
        .map(|row| row["id"].clone())
        .ok_or_else(|| "Missing occupied lane identity".into())
}

pub(super) fn vehicle(doc: &Value, cfg: &Config, pose: &Pose) -> Result<Value, String> {
    let request = cfg.requests.get(pose.slot).ok_or("Unknown pose slot")?;
    let x = rounded(pose.x)?;
    let segments = doc["body"]["paths"]["segments"]
        .as_array()
        .ok_or("Missing segments")?;
    // The reference classifies its rounded public body rows, including seam overlap.
    let segment = segments
        .iter()
        .find(|s| s["end"].as_f64().is_some_and(|end| x < end))
        .unwrap_or(&segments[segments.len() - 1]);
    let lanes = occupied(pose);
    let lane_ids = lanes
        .iter()
        .map(|lane| lane_id(segment, *lane))
        .collect::<Result<Vec<_>, _>>()?;
    let overlapping: Vec<_> = segments
        .iter()
        .filter(|s| {
            x >= s["start"].as_f64().unwrap_or(f64::INFINITY)
                && x - request.length < s["end"].as_f64().unwrap_or(f64::NEG_INFINITY)
        })
        .collect();
    Ok(json!({"slot":pose.slot,"id":request.id,"kind":request.kind,
        "x":x,"y":rounded(pose.y)?,"speed":rounded(pose.speed)?,"length":request.length,
        "lane":pose.lane,"target":pose.target,"lanes":lanes,"stopped":pose.speed <= 0.0,
        "segment":segment["key"],"segment_id":segment["id"],"lane_id":lane_id(segment,pose.lane)?,
        "lane_ids":lane_ids,"segments":overlapping.iter().map(|s| s["key"].clone()).collect::<Vec<_>>(),
        "segment_ids":overlapping.iter().map(|s| s["id"].clone()).collect::<Vec<_>>() }))
}

struct Trip {
    outcome: Value,
    entered: bool,
    observed: usize,
    stages: Vec<Value>,
    prior: Option<(usize, Value)>,
}

/// Project every committed step, preserving final rear-clear completion and evidence.
pub(super) fn project(doc: &Value, cfg: &Config, frames: &[Frame]) -> Result<Vec<Value>, String> {
    let end = frames.last().ok_or("No committed merge frames")?.step;
    let manifest = doc["body"]["inputs"]["requests"]
        .as_array()
        .ok_or("Missing demand")?;
    let demand = manifest.clone();
    let mut trips: Vec<_> = cfg
        .requests
        .iter()
        .map(|r| Trip {
            outcome: json!({"slot":r.slot,"id":r.id,"status":"unfinished","travel":null,
            "brake_events":0,"waiting":0,"required":0,"optional":0,
            "entry_step":null,"deck_step":null,"receive_step":null,"exit_step":null}),
            entered: false,
            observed: 0,
            stages: Vec::new(),
            prior: None,
        })
        .collect();
    let mut samples = Vec::with_capacity(frames.len());
    let mut peak = 0;
    let mut minimum: Option<f64> = None;
    let mut no_jumps = true;
    let mut continuity = true;
    let mut identity = cfg.requests.iter().enumerate().all(|(i, r)| r.slot == i)
        && cfg
            .requests
            .iter()
            .enumerate()
            .all(|(i, r)| cfg.requests[..i].iter().all(|other| other.id != r.id));
    let mut completed_slots = Vec::new();
    let mut prior_receiver = Vec::new();
    for frame in frames {
        let rows = frame
            .vehicles
            .iter()
            .map(|p| vehicle(doc, cfg, p))
            .collect::<Result<Vec<_>, _>>()?;
        for slot in &frame.braking {
            increment(
                &mut trips.get_mut(*slot).ok_or("Unknown brake slot")?.outcome,
                "brake_events",
            );
        }
        for event in &frame.events {
            let slot = event["slot"]
                .as_u64()
                .and_then(|v| usize::try_from(v).ok())
                .ok_or("Invalid event slot")?;
            let trip = trips.get_mut(slot).ok_or("Unknown event slot")?;
            match event["event"].as_str() {
                Some("start") => {
                    let reason = event["reason"].as_str().ok_or("Missing change reason")?;
                    increment(&mut trip.outcome, reason);
                }
                Some("complete") => {
                    trip.outcome["status"] = json!("completed");
                    trip.outcome["travel"] = json!(frame.step - cfg.requests[slot].arrival + 1);
                    trip.outcome["exit_step"] = json!(frame.step);
                    completed_slots.push(slot);
                }
                _ => {}
            }
        }
        for (index, row) in rows.iter().enumerate() {
            let slot = frame.vehicles[index].slot;
            identity &= frame.vehicles[..index].iter().all(|p| p.slot != slot);
            let trip = &mut trips[slot];
            trip.entered = true;
            trip.observed += 1;
            if !trip.stages.contains(&row["segment"]) {
                trip.stages.push(row["segment"].clone());
            }
            for (key, reached) in [
                ("entry_step", true),
                (
                    "deck_step",
                    row["x"].as_f64().unwrap_or(0.0)
                        >= doc["body"]["paths"]["deck_start"]
                            .as_f64()
                            .ok_or("Missing deck start")?,
                ),
                (
                    "receive_step",
                    row["x"].as_f64().unwrap_or(0.0)
                        >= doc["body"]["paths"]["deck_end"]
                            .as_f64()
                            .ok_or("Missing deck end")?,
                ),
            ] {
                if reached && trip.outcome[key].is_null() {
                    trip.outcome[key] = json!(frame.step);
                }
            }
            if let Some((prior_step, prior)) = &trip.prior {
                let dx = row["x"].as_f64().ok_or("Missing x")?
                    - prior["x"].as_f64().ok_or("Missing prior x")?;
                let dy = row["y"].as_f64().ok_or("Missing y")?
                    - prior["y"].as_f64().ok_or("Missing prior y")?;
                no_jumps &= frame.step == prior_step + 1
                    && dx >= -1e-8
                    && dx.hypot(dy) <= row["speed"].as_f64().ok_or("Missing speed")? + 3e-7;
            }
            trip.prior = Some((frame.step, row.clone()));
            if frame.vehicles[index].speed <= 0.0 {
                increment(&mut trip.outcome, "waiting");
            }
        }
        for (slot, trip) in trips.iter_mut().enumerate() {
            if cfg.requests[slot].arrival <= frame.step
                && !trip.entered
                && trip.outcome["status"] == "unfinished"
            {
                increment(&mut trip.outcome, "waiting");
            }
        }
        for (i, a) in frame.vehicles.iter().enumerate() {
            for (j, b) in frame.vehicles.iter().enumerate().skip(i + 1) {
                if a.lane == b.lane
                    || a.target == Some(b.lane)
                    || b.target == Some(a.lane)
                    || (a.target.is_some() && a.target == b.target)
                {
                    let ax = rows[i]["x"].as_f64().ok_or("Missing x")?;
                    let bx = rows[j]["x"].as_f64().ok_or("Missing x")?;
                    let gap = if ax >= bx {
                        ax - cfg.requests[a.slot].length - bx
                    } else {
                        bx - cfg.requests[b.slot].length - ax
                    };
                    minimum = Some(minimum.map_or(gap, |m| m.min(gap)));
                }
            }
        }
        let queued = frame.offmap + frame.vehicles.iter().filter(|p| p.speed <= 0.0).count();
        peak = peak.max(queued);
        let mut counts = json!({"requested":cfg.requests.iter().filter(|r| r.arrival<=frame.step).count(),
            "completed":completed_slots.len(),"unfinished":trips.len()-completed_slots.len(),
            "queued":queued,"offmap":frame.offmap,"peak":peak});
        for key in ["brake_events", "required", "optional", "waiting"] {
            counts[key] = json!(
                trips
                    .iter()
                    .map(|t| t.outcome[key].as_u64().unwrap_or(0))
                    .sum::<u64>()
            );
        }
        completed_slots.sort_unstable();
        let mut sample = json!({"step":frame.step,"vehicles":rows,"events":frame.events,"counts":counts,"completed_slots":completed_slots});
        if let Some(release) = cfg.receiver_release {
            sample["receiver"] =
                receiver::measure(&rows, &mut prior_receiver, frame.step >= release)?;
        }
        samples.push(sample);
    }
    let outcomes: Vec<_> = trips.iter().map(|t| t.outcome.clone()).collect();
    let report_trips: Vec<_> = trips
        .iter()
        .enumerate()
        .map(|(slot, t)| {
            let mut row = t.outcome.clone();
            if row["status"] == "completed" {
                continuity &=
                    t.stages == vec![json!("approach"), json!("deck"), json!("receiving")];
            }
            row["kind"] = json!(cfg.requests[slot].kind);
            row["observed_steps"] = json!(t.observed);
            row["segments"] = json!(t.stages);
            row["created_tick"] = demand[slot]["created_tick"].clone();
            row["created_substep"] = demand[slot]["created_substep"].clone();
            row
        })
        .collect();
    let summary = json!({"seed":doc["seed"],"end":end,"steps_per_tick":doc["body"]["inputs"]["steps_per_tick"],
        "checked_frames":frames.len(),"checks":{"identity_continuity":identity,"segment_continuity":continuity,
            "no_jumps":no_jumps,"safe_gap":minimum.is_none_or(|m|m>=cfg.gap-1e-7)},
        "min_gap":minimum,"required_gap":cfg.gap,"trips":report_trips,
        "limits":"Synthetic uncalibrated map; checks cover every committed movement step of this fixture only."});
    let final_sample = samples.last_mut().ok_or("No projected frames")?;
    final_sample["outcomes"] = json!(outcomes);
    final_sample["summary"] = summary;
    let mut layout = doc["body"]["paths"].clone();
    layout["gap"] = json!(cfg.gap);
    let mut setup = json!({"scenario":"east_crossing","duration":end,"steps_per_tick":doc["body"]["inputs"]["steps_per_tick"],
        "inputs":{"version":1,"motion":"required merge; fixed arrivals"},"layout":layout,"demand":demand});
    if let Some(release) = cfg.receiver_release {
        setup["inputs"]["receiver"] = receiver::setup(release);
    }
    Ok(samples.into_iter().enumerate().map(|(i,sample)| {
        let mut row = json!({"schema":"citiesspire.turn.v2","seed":doc["seed"],"scenario":"east_crossing",
            "event":"east_frame","tick":frames[i].step,"substep":0,"case":{},"state":{"sample":sample},"road_ids":{}});
        if i == 0 { row["setup"] = setup.clone(); }
        row
    }).collect())
}

fn increment(row: &mut Value, key: &str) {
    row[key] = json!(row[key].as_u64().unwrap_or(0) + 1);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture() -> Result<(Value, Config), String> {
        let doc: Value = serde_json::from_slice(include_bytes!(
            "../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))
        .map_err(|e| e.to_string())?;
        let cfg = Config::load(&doc)?;
        Ok((doc, cfg))
    }

    #[test]
    fn completion_keeps_brake_counts_and_last_observed_rear_overlap() -> Result<(), String> {
        let (doc, mut cfg) = fixture()?;
        cfg.requests.truncate(1);
        cfg.requests[0].arrival = 0;
        let pose = Pose {
            slot: 0,
            lane: 2,
            target: None,
            x: 1501.0,
            y: 24.0,
            speed: 1.0,
        };
        let frames = vec![
            Frame {
                test: None,
                step: 0,
                vehicles: vec![pose],
                events: vec![],
                offmap: 0,
                braking: vec![0],
            },
            Frame {
                test: None,
                step: 1,
                vehicles: vec![],
                events: vec![json!({"event":"complete","slot":0})],
                offmap: 0,
                braking: vec![],
            },
        ];
        let records = project(&doc, &cfg, &frames)?;
        let first = &records[0]["state"]["sample"];
        assert_eq!(first["vehicles"][0]["segments"], json!(["receiving"]));
        assert_eq!(first["counts"]["brake_events"], 1);
        let last = &records[1]["state"]["sample"];
        assert_eq!(last["outcomes"][0]["travel"], 2);
        assert_eq!(last["outcomes"][0]["brake_events"], 1);
        assert_eq!(last["outcomes"][0]["exit_step"], 1);
        assert_eq!(last["summary"]["trips"][0]["observed_steps"], 1);
        assert_eq!(last["completed_slots"], json!([0]));
        assert!(records[1].get("setup").is_none());
        Ok(())
    }

    #[test]
    fn seam_overlap_and_gap_use_rounded_public_coordinates() -> Result<(), String> {
        let (doc, cfg) = fixture()?;
        let frames = vec![Frame {
            test: None,
            step: 0,
            vehicles: vec![
                Pose {
                    slot: 0,
                    lane: 2,
                    target: Some(3),
                    x: 380.00000001,
                    y: 24.0,
                    speed: 1.0,
                },
                Pose {
                    slot: 1,
                    lane: 3,
                    target: None,
                    x: 350.00000001,
                    y: 48.0,
                    speed: 1.0,
                },
            ],
            events: vec![],
            offmap: 0,
            braking: vec![],
        }];
        // Lane 3 cannot occupy the deck, so use a physical seam overlap in lane 2.
        let mut frames = frames;
        frames[0].vehicles[0].target = None;
        frames[0].vehicles[1].lane = 2;
        let records = project(&doc, &cfg, &frames)?;
        let sample = &records[0]["state"]["sample"];
        assert_eq!(
            sample["vehicles"][0]["segments"],
            json!(["approach", "deck"])
        );
        assert_eq!(sample["vehicles"][0]["segment"], "deck");
        assert_eq!(sample["summary"]["min_gap"], json!(16.0));
        Ok(())
    }
}
