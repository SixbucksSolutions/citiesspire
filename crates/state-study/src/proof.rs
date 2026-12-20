//! Exact bytes, independent shards, insertion perturbation, handle churn,
//! and a cross-layout restart while a vehicle holds both lanes.
use crate::bench::toggle;
use crate::ecs::{Bevy, Hecs};
use crate::image::{Image, populate};
use crate::plain::{ColumnStore, VecStore};
use crate::store::{Car, Store};
use crate::traffic::{Counts, tick};
use serde_json::{Value, json};
use std::io::Write;
use std::path::Path;

const N: usize = 193;
const TICKS: usize = 96;
const CHECKPOINT: usize = 9;

fn advance<S: Store>(
    s: &mut S,
    t: usize,
    counts: &mut Counts,
    bulk: bool,
    workers: usize,
) -> Result<Vec<u8>, String> {
    toggle(s, N, t);
    counts.add(tick(s, &mut [Car::default(); N], t, bulk, workers));
    let image = Image::capture(s, t + 1, *counts);
    // Always return the bytes. Invalid candidate rows need to reach the
    // comparator too, so an absent car or reservation leaves evidence.
    image.bytes()
}

pub(crate) fn check_row(
    expected: &[u8],
    actual: &[u8],
    step: usize,
    tag: &str,
    evidence: &Path,
) -> Result<(), String> {
    if expected == actual {
        return Ok(());
    }
    let index = expected
        .iter()
        .zip(actual)
        .position(|(x, y)| x != y)
        .unwrap_or(expected.len().min(actual.len()));
    let dir = evidence.join(format!("{tag}-step-{step}-byte-{index}"));
    std::fs::create_dir_all(evidence).map_err(|e| e.to_string())?;
    std::fs::create_dir(&dir).map_err(|e| format!("cannot retain first difference: {e}"))?;
    for (name, row) in [("reference.jsonl", expected), ("candidate.jsonl", actual)] {
        let mut file = std::fs::File::create_new(dir.join(name)).map_err(|e| e.to_string())?;
        file.write_all(row)
            .and_then(|()| file.write_all(b"\n"))
            .map_err(|e| e.to_string())?;
    }
    Err(format!(
        "first difference: {tag} step {step} byte {index} saved to {}",
        dir.display()
    ))
}

type Stream = Vec<Vec<u8>>;

fn verify<S: Store>(name: &str, rows: &Stream, evidence: &Path) -> Result<usize, String> {
    let mut matches = 0;
    for (bulk, workers, reverse) in [
        (false, 1, true),
        (true, 1, false),
        (true, 2, true),
        (false, 4, false),
    ] {
        let mut s = populate::<S>(N, 127, reverse);
        let mut totals = Counts::default();
        let tag = format!("{name}-{bulk}-{workers}");
        for (t, row) in rows.iter().enumerate() {
            let actual = advance(&mut s, t, &mut totals, bulk, workers)?;
            check_row(row, &actual, t + 1, &tag, evidence)?;
            matches += 1;
        }
    }
    // Resume another store's checkpoint with new handles and three shards.
    let checkpoint = Image::decode(&rows[CHECKPOINT - 1])?;
    let mut totals = checkpoint.totals;
    let from = checkpoint.step;
    let mut s = checkpoint.restore::<S>()?;
    for (t, row) in rows.iter().enumerate().skip(from) {
        let actual = advance(&mut s, t, &mut totals, true, 3)?;
        check_row(row, &actual, t + 1, &format!("{name}-resume"), evidence)?;
        matches += 1;
    }
    Ok(matches)
}

/// One vacancy, two simultaneous claims with identical priority and position.
/// Observe both the naive first visitor and the explicit slot tie-break.
fn contest<S: Store>() -> Result<Value, String> {
    let mut first = Vec::new();
    let mut ordered = Vec::new();
    for reverse in [false, true] {
        let mut store = populate::<S>(2, 0, reverse);
        let mut claims = Vec::new();
        store.visit(|c| claims.push(c.key.slot));
        if claims.len() != 2 {
            return Err("incomplete claim set".into());
        }
        first.push(claims[0]);
        claims.sort_unstable();
        if claims != [0, 1] {
            return Err("unexpected claim keys".into());
        }
        ordered.push(claims[0]);
    }
    Ok(json!({"first_visitor":first,"stable_tiebreak":ordered}))
}

pub(crate) fn prove(dir: &Path, inject: bool) -> Result<Value, String> {
    let mut reference = populate::<VecStore>(N, 127, false);
    let mut totals = Counts::default();
    let rows: Stream = (0..TICKS)
        .map(|t| advance(&mut reference, t, &mut totals, false, 1))
        .collect::<Result<_, _>>()?;
    for (i, bytes) in rows.iter().enumerate() {
        let image = Image::decode(bytes)?;
        if image.cars.len() != N
            || image
                .cars
                .iter()
                .enumerate()
                .any(|(slot, c)| c.key.slot != slot)
        {
            return Err(format!("invalid reference at step {}", i + 1));
        }
        if i + 1 == CHECKPOINT && !image.cars.iter().any(|c| c.motion.remaining != 0) {
            return Err("reference must hold a lane change".into());
        }
    }
    if totals.exits == 0 || totals.released == 0 || totals.brakes == 0 {
        return Err("insufficient traffic exercise".into());
    }
    let count = verify::<VecStore>("vec", &rows, dir)?
        + verify::<ColumnStore>("columns", &rows, dir)?
        + verify::<Hecs>("hecs", &rows, dir)?
        + verify::<Bevy>("bevy", &rows, dir)?;
    if inject {
        let expected = &rows[CHECKPOINT - 1];
        let mut faulty = Image::decode(expected)?;
        let car = faulty
            .cars
            .iter_mut()
            .find(|c| c.motion.remaining != 0)
            .ok_or("no active change")?;
        car.motion.target = car.motion.lane;
        car.motion.remaining = 0;
        check_row(expected, &faulty.bytes()?, CHECKPOINT, "injected", dir)?;
        return Err("injection escaped comparison".into());
    }
    Ok(
        json!({"schema":"citiesspire.state-study.v001","exact_rows":count,"workers":[1,2,3,4],
        "checkpoint":CHECKPOINT,"traffic":totals,"passed":true,
        "claims":{"vec":contest::<VecStore>()?,"columns":contest::<ColumnStore>()?,
                  "hecs":contest::<Hecs>()?,"bevy":contest::<Bevy>()?}}),
    )
}
