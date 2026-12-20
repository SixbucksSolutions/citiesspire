//! Fresh process per trial. Capture diagnostics outside the measured movement loop.
use crate::image::{Image, populate};
use crate::store::{Car, Freight, Store};
use crate::traffic::{Counts, tick};
use serde_json::{Value, json};
use std::hint::black_box;
use std::time::Instant;

pub(crate) fn toggle<S: Store>(s: &mut S, n: usize, step: usize) -> u64 {
    // 1/16 of the slots per step. After 16 steps all are loaded, after 32 none are.
    let loading = (step / 16).is_multiple_of(2);
    for slot in (step % 16..n).step_by(16) {
        let value = loading.then_some(Freight((slot as u64).wrapping_add(17)));
        s.freight(slot, value);
    }
    let mut sum = 0_u64;
    s.each_freight(|key, f| sum = sum.wrapping_add(f.0 ^ (key.slot as u64).rotate_left(8)));
    sum
}

fn sweep<S: Store>(s: &mut S, steps: usize) {
    for t in 0..steps {
        s.each(|key, m, d| {
            let limit = if (key.slot + t).is_multiple_of(17) {
                d.top / 2
            } else {
                d.top
            };
            m.speed = (m.speed + 3).min(limit);
            m.x += i64::from(m.speed);
        });
        black_box(&*s);
    }
}

fn traffic<S: Store>(s: &mut S, active: usize, ticks: usize, bulk: bool) -> (Counts, Vec<u128>) {
    let mut totals = Counts::default();
    let mut scratch = vec![Car::default(); active];
    let mut times = Vec::with_capacity(ticks);
    for t in 0..ticks {
        let start = Instant::now();
        totals.add(tick(s, &mut scratch, t, bulk, 1));
        times.push(start.elapsed().as_nanos());
    }
    (totals, times)
}

fn micros(times: &[u128]) -> u128 {
    times.iter().sum::<u128>() / 1000
}

pub(crate) fn bench<S: Store>(
    name: &str,
    active: usize,
    cold: usize,
    ticks: usize,
    mode: &str,
) -> Result<Value, String> {
    let start = Instant::now();
    let mut s = populate::<S>(active, cold, false);
    let build = start.elapsed().as_micros();

    let start = Instant::now();
    sweep(&mut s, ticks);
    let sweep_us = start.elapsed().as_micros();
    let mut ledger = 0_u64;
    s.visit(|car| {
        ledger = ledger.wrapping_add(
            car.motion
                .x
                .unsigned_abs()
                .wrapping_mul(car.key.slot as u64 + 1),
        )
    });
    let start = Instant::now();
    for t in 0..ticks {
        ledger = ledger.wrapping_add(black_box(toggle(&mut s, active, t)));
    }
    let churn = start.elapsed().as_micros();
    if mode == "--resident" {
        let mut people = 0;
        let mut buildings = 0;
        s.visit_cold(
            |p| {
                black_box(p);
                people += 1;
            },
            |b| {
                black_box(b);
                buildings += 1;
            },
        );
        return Ok(
            json!({"active":active,"cold":cold,"ticks":ticks,"backend":name,
        "people":people,"buildings":buildings,"ledger":ledger,"build_us":build,
        "sweep_us":sweep_us,"churn_us":churn,"passed":people+buildings==cold}),
        );
    }
    // Restart the same traffic workload in each mode. Releasing the traversal
    // workload first avoids measuring its churn-dependent layout as initial state.
    drop(s);
    let timed = |bulk| {
        let mut run = populate::<S>(active, cold, false);
        let (counts, times) = traffic(&mut run, active, ticks, bulk);
        let start = Instant::now();
        let bytes = Image::capture(&mut run, ticks, counts).bytes()?;
        Ok::<_, String>((times, bytes, counts, start.elapsed().as_micros()))
    };
    let bulk_first = mode == "--bulk-first";
    let first = timed(bulk_first)?;
    let second = timed(!bulk_first)?;
    let ((mut times, canonical, totals, snapshot), (keyed_times, direct_image, _, _)) =
        if bulk_first {
            (first, second)
        } else {
            (second, first)
        };
    let evidence = std::path::Path::new("target/state-study-differences");
    crate::proof::check_row(&direct_image, &canonical, ticks, "keyed-bulk", evidence)?;
    drop(direct_image);
    let start = Instant::now();
    let saved = Image::decode(&canonical)?;
    let (at, prior) = (saved.step, saved.totals);
    let mut restored = saved.restore::<S>()?;
    let restore = start.elapsed().as_micros();
    crate::proof::check_row(
        &canonical,
        &Image::capture(&mut restored, at, prior).bytes()?,
        ticks,
        "restore",
        evidence,
    )?;
    let mut hash = blake2s_simd::State::new();
    hash.update(&ledger.to_le_bytes());
    hash.update(&canonical);
    let digest = hash.finalize().to_hex().to_string();
    times.sort_unstable();
    Ok(json!({
        "backend":name,"active":active,"cold":cold,"ticks":ticks,"build_us":build,
        "sweep_us":sweep_us,"churn_us":churn,"keyed_us":micros(&keyed_times),
        "traffic_us":micros(&times),"p99_us":times[(99*ticks).div_ceil(100)-1]/1000,
        "max_us":times[ticks-1]/1000,"snapshot_us":snapshot,"restore_us":restore,
        "bytes":canonical.len(),"digest":digest,"exits":totals.exits,
        "changes":totals.changes,"released":totals.released,"brakes":totals.brakes,
        "distance":totals.distance,"passed":true,
        "bulk_first":bulk_first,"sparse_freight":cfg!(feature="sparse-freight") && name=="bevy"
    }))
}
