//! Retain every birth and route transition. Compare all live poses in memory
//! before releasing the current second; only sampled road views go to disk.
use super::{
    Batch, STEPS,
    crossing::{Event, Pose},
};
use serde_json::{Value, json};
use std::{io::Write, path::Path};

pub(super) fn save(file: &Path, v: &Value) -> Result<(), String> {
    let mut output = std::fs::File::create_new(file).map_err(|e| e.to_string())?;
    serde_json::to_writer(&mut output, v).map_err(|e| e.to_string())?;
    output
        .write_all(b"\n")
        .and_then(|()| output.flush())
        .map_err(|e| e.to_string())
}

fn event(e: &Event) -> Value {
    match e {
        Event::Admit(n) => json!([0, n]),
        Event::Transfer(n, to) => json!([1, n, to]),
        Event::Exit(n) => json!([2, n]),
    }
}

fn pose(p: &Pose) -> Value {
    json!([p.vehicle, p.lane, p.front, p.speed])
}

fn lateral(batch: &Batch, sub: usize) -> Vec<(u32, usize, usize, bool)> {
    batch.lateral[sub]
        .iter()
        .map(|e| (e.vehicle, e.from, e.to, e.start))
        .collect()
}

fn passes(batch: &Batch, sub: usize) -> Vec<(u32, usize, usize, u64, u64)> {
    batch.passes[sub]
        .iter()
        .map(|p| (p.vehicle, p.home, p.away, p.start, p.returning))
        .collect()
}

pub(super) fn agree(
    dir: &Path,
    step: usize,
    sub: usize,
    one: &[Batch; 2],
    two: &[Batch; 2],
) -> Result<(), String> {
    for d in 0..2 {
        let (a, b) = (&one[d], &two[d]);
        let (x, y) = (a.poses(sub), b.poses(sub));
        let (u, v) = (a.events(sub), b.events(sub));
        if a.counts[sub] != b.counts[sub]
            || x != y
            || u != v
            || a.lateral[sub] != b.lateral[sub]
            || a.passes[sub] != b.passes[sub]
        {
            let pos = (0..x.len().max(y.len())).find(|&i| x.get(i) != y.get(i));
            save(
                &dir.join("difference.json"),
                &json!({"step":step,"direction":(["west","east"][d]),
        "one_lane_events":lateral(a,sub),"two_lane_events":lateral(b,sub),
        "one_passes":passes(a,sub),"two_passes":passes(b,sub),
        "one":a.counts[sub].array(),"two":b.counts[sub].array(),"one_events":u.iter().map(event).collect::<Vec<_>>(),
        "two_events":v.iter().map(event).collect::<Vec<_>>(),"one_pose":pos.and_then(|i|x.get(i)).map(pose),
        "two_pose":pos.and_then(|i|y.get(i)).map(pose)}),
            )?;
            return Err(format!("Full day replay diverged at movement {step}"));
        }
        if a.counts[sub].active != x.len() {
            return Err(format!("Population differs at {step}"));
        }
    }
    Ok(())
}

pub(super) fn line(
    step: usize,
    batch: &[Batch; 2],
    births: &[u8],
    view: Option<&Value>,
    setup: Option<&Value>,
    peak: Option<&Value>,
) -> Result<Vec<u8>, String> {
    let sub = step % STEPS;
    let mut buf = Vec::with_capacity(312 + births.len());
    buf.extend_from_slice(br#"{"case":{},"event":"day_frame","road_ids":{},"scenario":"full_day","schema":"citiesspire.turn.v2","seed":42,"#);
    if let Some(setup) = setup {
        buf.extend_from_slice(br#""setup":"#);
        serde_json::to_writer(&mut buf, setup).map_err(|e| e.to_string())?;
        buf.push(b',');
    }
    buf.extend_from_slice(br#""state":{"sample":{"births":"#);
    buf.extend_from_slice(births);
    buf.extend_from_slice(br#","counts":"#);
    serde_json::to_writer(&mut buf, &batch.each_ref().map(|b| b.counts[sub].array()))
        .map_err(|e| e.to_string())?;
    buf.extend_from_slice(br#","events":"#);
    let events = batch
        .each_ref()
        .map(|s| s.events(sub).iter().map(event).collect::<Vec<_>>());
    serde_json::to_writer(&mut buf, &events).map_err(|e| e.to_string())?;
    if batch.iter().any(|b| !b.lateral[sub].is_empty()) {
        buf.extend_from_slice(br#","lane_events":"#);
        serde_json::to_writer(&mut buf, &batch.each_ref().map(|b| lateral(b, sub)))
            .map_err(|e| e.to_string())?;
    }
    if let Some(snapshot) = peak {
        buf.extend_from_slice(br#","peak":"#);
        serde_json::to_writer(&mut buf, snapshot).map_err(|e| e.to_string())?;
    }
    write!(buf, ",\"second\":{}", step / STEPS).map_err(|e| e.to_string())?;
    if let Some(view) = view {
        buf.extend_from_slice(br#","view":"#);
        serde_json::to_writer(&mut buf, view).map_err(|e| e.to_string())?;
    }
    writeln!(buf, "}}}},\"substep\":{sub},\"tick\":{step}}}").map_err(|e| e.to_string())?;
    Ok(buf)
}
