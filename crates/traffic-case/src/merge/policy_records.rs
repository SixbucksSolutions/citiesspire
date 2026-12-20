//! Projections of committed paired policy runs; no motion decisions live here.
use super::policies::STEPS;
use super::records::{occupied, rounded};
use super::{Config, Frame};
use serde_json::{Value, json};

fn increment(row: &mut Value, key: &str) {
    row[key] = json!(row[key].as_u64().unwrap_or(0) + 1);
}

pub(super) fn side(
    cfg: &Config,
    frames: &[Frame],
    arrivals: &[usize],
    weave: bool,
    open: usize,
    fork: f64,
) -> Result<Vec<Value>, String> {
    let mut trips: Vec<_> = cfg.requests.iter().map(|r| json!({"slot":r.slot,"id":r.id,"status":"unfinished","travel":null,"brake_events":0,"waiting":0,"required":0,"optional":0})).collect();
    let mut entered = vec![false; trips.len()];
    let mut crossed = vec![false; trips.len()];
    let mut branches = vec![Value::Null; trips.len()];
    let mut completed = Vec::new();
    let mut exits = Vec::new();
    let mut peak = 0;
    let mut checked = Value::Null;
    let mut outcome = "approaching";
    let mut focus_brakes = 0;
    let mut result = Vec::new();
    for frame in frames {
        let mut events = frame.events.clone();
        if let Some(test) = &frame.test {
            checked = test.clone();
            if test["eligible"] == false {
                outcome = "committed";
            }
        }
        let mut rows = Vec::new();
        for p in &frame.vehicles {
            let r = cfg.requests.get(p.slot).ok_or("Unknown policy pose")?;
            entered[p.slot] = true;
            if p.speed <= 0.0 {
                increment(&mut trips[p.slot], "waiting");
            }
            let x = rounded(p.x)?;
            if weave && x >= fork && !crossed[p.slot] {
                crossed[p.slot] = true;
                events.push(json!({"event":"fork","slot":p.slot,"lane":p.lane}));
            }
            rows.push(json!({"slot":p.slot,"id":r.id,"kind":r.kind,"x":x,"y":rounded(p.y)?,"speed":rounded(p.speed)?,"length":r.length,"lane":p.lane,"target":p.target,"lanes":occupied(p),"stopped":p.speed <= 0.0}));
        }
        for event in &events {
            let slot = event["slot"]
                .as_u64()
                .and_then(|s| usize::try_from(s).ok())
                .ok_or("Invalid policy event slot")?;
            let trip = trips.get_mut(slot).ok_or("Unknown policy event slot")?;
            match event["event"].as_str() {
                Some("start") => increment(
                    trip,
                    event["reason"].as_str().ok_or("Missing policy reason")?,
                ),
                Some("brake") => increment(trip, "brake_events"),
                Some("fork") => {
                    branches[slot] = json!(if event["lane"] == 2 {
                        "exit"
                    } else {
                        "through"
                    });
                }
                Some("complete") => {
                    trip["status"] = json!("completed");
                    trip["travel"] = json!(frame.step - arrivals[slot] + 1);
                    if weave {
                        trip["branch"] = branches[slot].clone();
                    }
                    completed.push(slot);
                    exits.push(json!({"slot":slot,"id":trip["id"],"step":frame.step}));
                }
                _ => {}
            }
            if slot == 0 {
                match event["event"].as_str() {
                    Some("brake") => focus_brakes += 1,
                    Some("start") => outcome = "changing",
                    Some("finish") => outcome = "committed",
                    Some("fork") => outcome = if event["lane"] == 2 { "exit" } else { "missed" },
                    _ => {}
                }
            }
        }
        let offmap: Vec<_> = arrivals
            .iter()
            .enumerate()
            .filter(|(slot, a)| **a <= frame.step && !entered[*slot])
            .map(|(slot, _)| slot)
            .collect();
        for slot in &offmap {
            increment(&mut trips[*slot], "waiting");
        }
        completed.sort_unstable();
        exits.sort_by_key(|e| e["slot"].as_u64());
        let queued = frame.offmap + frame.vehicles.iter().filter(|p| p.speed <= 0.0).count();
        peak = peak.max(queued);
        let mut counts = json!({"requested":arrivals.iter().filter(|a|**a <= frame.step).count(),"completed":completed.len(),"unfinished":trips.len()-completed.len(),"queued":queued,"offmap":frame.offmap,"peak":peak});
        for key in ["brake_events", "required", "optional", "waiting"] {
            counts[key] = json!(
                trips
                    .iter()
                    .map(|t| t[key].as_u64().unwrap_or(0))
                    .sum::<u64>()
            );
        }
        let mut sample = json!({"step":frame.step,"vehicles":rows,"events":events,"counts":counts});
        if weave {
            let focus = rows.iter().find(|r| r["slot"] == 0);
            let mut gap: Option<f64> = None;
            if let Some(car) = focus {
                for other in &rows {
                    if other["slot"] == 0 {
                        continue;
                    }
                    let x = other["x"].as_f64().ok_or("Missing x")?;
                    let cx = car["x"].as_f64().ok_or("Missing x")?;
                    let lanes = car["lanes"].as_array().ok_or("Missing lanes")?;
                    if x >= cx
                        && other["lanes"]
                            .as_array()
                            .ok_or("Missing lanes")?
                            .iter()
                            .any(|l| lanes.contains(l))
                    {
                        let g = x - other["length"].as_f64().ok_or("Missing length")? - cx;
                        gap = Some(gap.map_or(g, |prior| prior.min(g)));
                    }
                }
            }
            sample["driver"] = json!({"lane":focus.map(|c|c["lane"].clone()),"lanes":focus.map_or_else(||json!([]),|c|c["lanes"].clone()),"speed":focus.map(|c|c["speed"].clone()),"gap":gap.map(rounded).transpose()?,"brake_events":focus_brakes,"outcome":outcome,"last_test":checked});
        } else {
            sample["substep"] = json!(frame.step % STEPS);
            sample["closed"] = json!(frame.step < open);
            sample["completed_slots"] = json!(completed);
            sample["offmap_slots"] = json!(offmap);
            sample["exits"] = json!(exits);
        }
        result.push(sample);
    }
    if weave {
        for trip in &mut trips {
            if trip["status"] == "completed" {
                let slot = trip["slot"]
                    .as_u64()
                    .and_then(|s| usize::try_from(s).ok())
                    .ok_or("Missing slot")?;
                let exit = trip["branch"] == "exit";
                if exit != (slot == 0 || cfg.requests[slot].lane != 1) {
                    trip["status"] = json!("missed");
                }
            }
            trip["route_result"] = if trip["status"] == "missed" {
                json!("missed_exit")
            } else {
                trip.get("branch").cloned().unwrap_or(json!("unfinished"))
            };
        }
    }
    result.last_mut().ok_or("Empty policy frames")?["outcomes"] = json!(trips);
    Ok(result)
}

fn effects(a: &Value, b: &Value) -> Result<Value, String> {
    let a = a.as_array().ok_or("Missing baseline outcomes")?;
    let b = b.as_array().ok_or("Missing candidate outcomes")?;
    let mut rows = Vec::new();
    let mut paired = 0;
    let mut total = 0;
    let mut others = 0;
    let mut focus = Value::Null;
    if a.len() != b.len() {
        return Err("Unpaired traffic demand".into());
    }
    for (left, right) in a.iter().zip(b) {
        if left["id"] != right["id"] || left["slot"] != right["slot"] {
            return Err("Different driver identity across arms".into());
        }
        let saved = left["travel"]
            .as_i64()
            .zip(right["travel"].as_i64())
            .map(|(x, y)| x - y);
        if let Some(s) = saved {
            paired += 1;
            total += s;
            if left["slot"] == 0 {
                focus = json!(s);
            } else {
                others += s;
            }
        }
        rows.push(json!({"slot":left["slot"],"id":left["id"],"base_time":left["travel"],"time":right["travel"],"saved":saved,"base_brakes":left["brake_events"],"brakes":right["brake_events"]}));
    }
    Ok(
        json!({"trips":rows,"paired":paired,"focus_saved":focus,"others_saved":others,"net_saved":total,"base_unfinished":a.iter().filter(|r|r["travel"].is_null()).count(),"unfinished":b.iter().filter(|r|r["travel"].is_null()).count()}),
    )
}

pub(super) fn project(
    seed: i64,
    mut setup: Value,
    cfg: &Config,
    base: &[Frame],
    candidate: &[Frame],
) -> Result<Vec<Value>, String> {
    let weave = setup["scenario"] == "exit_weave";
    let mut arrivals: Vec<_> = cfg.requests.iter().map(|r| r.arrival).collect();
    let open = setup["inputs"]["baseline"]["open_step"]
        .as_u64()
        .and_then(|n| usize::try_from(n).ok())
        .unwrap_or(0);
    let fork = setup["layout"]["fork"].as_f64().unwrap_or(f64::INFINITY);
    let a = side(cfg, base, &arrivals, weave, open, fork)?;
    if weave {
        for (slot, arrival) in arrivals.iter_mut().enumerate() {
            *arrival = setup["inputs"]["requests"]["closed"][slot]["arrival"]
                .as_u64()
                .and_then(|n| usize::try_from(n).ok())
                .ok_or("Missing closed arrival")?;
        }
    }
    let b = side(cfg, candidate, &arrivals, weave, open, fork)?;
    let end = a.len().max(b.len()) - 1;
    setup["duration"] = json!(end);
    let effect = effects(
        &a.last().ok_or("Missing side")?["outcomes"],
        &b.last().ok_or("Missing side")?["outcomes"],
    )?;
    let mut turns = Vec::new();
    for step in 0..=end {
        let mut sample = json!({"step":step,"substep":step%STEPS});
        for (key, rows) in if weave {
            [("open", &a), ("closed", &b)]
        } else {
            [("baseline", &a), ("candidate", &b)]
        } {
            let mut row = rows.get(step).cloned().unwrap_or(Value::Null);
            if weave && row.is_null() {
                row = rows.last().ok_or("Missing side")?.clone();
                row["step"] = json!(step);
                row["events"] = json!([]);
                row.as_object_mut()
                    .ok_or("Missing sample")?
                    .remove("outcomes");
            }
            sample[key] = row;
        }
        if !weave && step == end {
            sample["effects"] = effect.clone();
        }
        let mut turn = json!({"schema":"citiesspire.turn.v2","seed":seed,"scenario":setup["scenario"],"event":if weave {"weave_frame"} else {"pass_frame"},"tick":step,"substep":step%STEPS,"case":{},"state":{"sample":sample},"road_ids":{}});
        if step == 0 {
            turn["setup"] = setup.clone();
        }
        turns.push(turn);
    }
    Ok(turns)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn config() -> Result<Config, String> {
        let doc: Value = serde_json::from_slice(include_bytes!(
            "../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))
        .map_err(|e| e.to_string())?;
        let mut cfg = Config::load(&doc)?;
        cfg.requests.truncate(1);
        cfg.requests[0].arrival = 0;
        Ok(cfg)
    }

    fn empty(step: usize) -> Frame {
        Frame {
            step,
            vehicles: vec![],
            events: vec![],
            offmap: 1,
            braking: vec![],
            test: None,
        }
    }

    #[test]
    fn shorter_passing_side_is_null_and_final_effects_retain_unfinished() -> Result<(), String> {
        let cfg = config()?;
        let turns = project(
            42,
            json!({"scenario":"passing_lane"}),
            &cfg,
            &[empty(0)],
            &[empty(0), empty(1)],
        )?;
        assert!(turns[1]["state"]["sample"]["baseline"].is_null());
        let sample = &turns[1]["state"]["sample"];
        assert_eq!(sample["effects"]["paired"], 0);
        assert_eq!(sample["effects"]["base_unfinished"], 1);
        assert_eq!(sample["candidate"]["outcomes"][0]["waiting"], 2);
        assert_eq!(turns[0]["setup"]["duration"], 1);
        assert!(turns[1].get("setup").is_none());
        Ok(())
    }

    #[test]
    fn shorter_weave_side_does_not_repeat_events_or_outcomes() -> Result<(), String> {
        let cfg = config()?;
        let mut first = empty(0);
        first.events.push(json!({"event":"brake","slot":0}));
        first.test = Some(json!({"eligible":false}));
        let turns = project(
            42,
            json!({"scenario":"exit_weave","inputs":{"requests":{"closed":[{"arrival":0}]}}}),
            &cfg,
            &[first],
            &[empty(0), empty(1)],
        )?;
        let row = &turns[1]["state"]["sample"]["open"];
        assert_eq!(row["events"], json!([]));
        assert!(row.get("outcomes").is_none());
        assert_eq!(row["driver"]["brake_events"], 1);
        assert_eq!(row["driver"]["outcome"], "committed");
        assert_eq!(row["step"], 1);
        Ok(())
    }
}
