use super::*;
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, error::Error, fmt::Write as _};
use uuid::Uuid;

type Test = Result<(), Box<dyn Error>>;

fn trip(west: bool) -> DemandEvent {
    crossing::tests::event(usize::from(!west), 0, DAY - 1, !west)
}

#[test]
fn midnight_release_uses_the_exact_last_substep() -> Test {
    let net = [Network::new(true)?, Network::new(false)?];
    let trips = [vec![trip(true)], vec![trip(false)]];
    let roads = road_network(&net)?;
    let start = || -> Result<_, String> {
        let mut crossing = Crossing::new(&roads, &net, &trips, crossing::Policy::Mandatory)?;
        // Nothing moves before the last second of the day.
        crossing.skip(DAY - 1)?;
        Ok(crossing)
    };
    let mut book = [Ledger::new(&net[0], 1), Ledger::new(&net[1], 1)];
    let mut end = None;
    let mut born = Vec::new();
    let dir = std::env::temp_dir().join(format!("day-test-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let file = dir.join("short.jsonl");
    let mut log = Log::with_limit(&file, MAX_LINES)?;
    let mut accepted = true;
    let report = alternate(
        DAY - 1..DAY + 1100,
        start()?,
        start()?,
        Crossing::second,
        |t, a, b| {
            for sub in 0..STEPS {
                let step = t as usize * STEPS + sub;
                record::agree(&dir, step, sub, a, b)?;
                for i in 0..2 {
                    book[i].verify(
                        &net[i],
                        &trips[i],
                        step,
                        a[i].counts[sub],
                        a[i].events(sub),
                        &mut born,
                    )?;
                }
                if step + 1 == MIDNIGHT {
                    assert_eq!(book.each_ref().map(|s| s.arrived), [0, 0]);
                }
                // Even the first record exceeds the writer's byte limit. Keep moving.
                let mut line = Vec::with_capacity(if t == DAY - 1 && sub == 0 {
                    16 * 1024 * 1024 + 1
                } else {
                    3
                });
                line.extend_from_slice(b"{}\n");
                accepted = log.append(line, b"{}\n", 0, 0, 0)?;
                if book.iter().all(|s| s.arrived == 1) {
                    end = Some(step + 1);
                    return Ok(true);
                }
            }
            Ok(false)
        },
    )?;
    let elapsed = end.ok_or("Trips did not drain")?;
    assert!(!accepted);
    let error = log
        .finish(&file, elapsed - MIDNIGHT + STEPS)
        .expect_err("Failed trace must be incomplete");
    assert!(error.contains("overflow"));
    assert_eq!(fs::metadata(&file)?.len(), 0);
    assert_eq!(born.len(), 2);
    for i in 0..2 {
        book[i].final_check(&net[i])?;
        assert_eq!(
            book[i].cost,
            (book[i].last_exit - (MIDNIGHT - STEPS)) as u64
        );
    }
    assert_eq!(elapsed, book[1].last_exit);
    assert!(elapsed > MIDNIGHT);
    assert_eq!(report["one"]["ticks"], report["two"]["ticks"]);
    assert_eq!(
        report["one"]["ticks"],
        (elapsed - MIDNIGHT).div_ceil(STEPS) + 1
    );
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn duplicate_or_skipped_movement_fails() -> Test {
    let net = Network::new(true)?;
    let trip = trip(true);
    let prior = Counts {
        requested: 1,
        active: 1,
        ..Counts::default()
    };
    let first = (DAY as usize - 1) * STEPS;
    for event in [
        Event::Exit(0),
        Event::Admit(0),
        Event::Transfer(0, usize::MAX),
        Event::Exit(42),
    ] {
        let mut b = Ledger::new(&net, 1);
        let mut births = vec![];
        let input = std::slice::from_ref(&trip);
        b.verify(&net, input, first, prior, &[Event::Admit(0)], &mut births)?;
        assert!(
            b.verify(&net, input, first + 1, prior, &[event], &mut births)
                .is_err()
        );
    }
    Ok(())
}

#[test]
fn retain_first_worker_difference() -> Test {
    let dir = std::env::temp_dir().join(format!("day-first-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let mut a = [Batch::default(), Batch::default()];
    let mut b = [Batch::default(), Batch::default()];
    a[1].changes.push(Event::Transfer(3, 4));
    b[1].changes.push(Event::Transfer(3, 5));
    a[1].ends[1].1 = 1;
    b[1].ends[1].1 = 1;
    record::agree(&dir, 0, 0, &a, &b)?;
    assert!(record::agree(&dir, 1, 1, &a, &b).is_err());
    let mismatch: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(mismatch["direction"], "east");
    assert_eq!(mismatch["step"], 1);
    assert_eq!(mismatch["one_events"], json!([[1, 3, 4]]));
    assert_eq!(mismatch["two_events"], json!([[1, 3, 5]]));
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn follow_matches_unobserved_day_through_queues_transfers_and_exit() -> Test {
    let dir = std::env::temp_dir().join(format!("day-follow-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let mut nets = [Network::new(true)?, Network::new(false)?];
    for link in nets.iter_mut().flat_map(|net| &mut net.links) {
        link.length = 45_000;
    }
    let demand = [0, 1].map(|side| {
        (0..100)
            .map(|slot| crossing::tests::event(side, slot, 1, slot % 7 == 0))
            .collect::<Vec<_>>()
    });
    let slots = [98, 99];
    let mut tracks = std::array::from_fn(|i| follow::Track::new(&nets[i], &demand[i][slots[i]]));
    let roads = road_network(&nets)?;
    let start = |observe: bool| -> Result<_, String> {
        let policy = crossing::Policy::Mandatory;
        let mut crossing = Crossing::new(&roads, &nets, &demand, policy)?;
        if observe {
            for i in 0..2 {
                crossing.watch(i, demand[i][slots[i]].slot);
            }
        }
        Ok(crossing)
    };
    let mut plain = start(false)?;
    let mut reference = [Batch::default(), Batch::default()];
    let mut following = false;
    let mut braking = false;
    alternate(
        0..300,
        start(true)?,
        start(true)?,
        Crossing::second,
        |second, a, b| {
            plain.second(&mut reference, 1)?;
            for sub in 0..STEPS {
                let tick = second as usize * STEPS + sub;
                record::agree(&dir, tick, sub, a, b)?;
                record::agree(&dir, tick, sub, a, &reference)?;
                for i in 0..2 {
                    tracks[i].compare(&dir, tick, &a[i], &b[i])?;
                    let Some(row) = a[i].decisions[sub] else {
                        continue;
                    };
                    let observed = a[i].poses(sub).iter().find(|p| p.vehicle == row.vehicle);
                    assert_eq!(
                        row.after
                            .map(|(_, link, front, speed)| (link, front, speed)),
                        observed.map(|p| (p.lane, p.front, p.speed))
                    );
                    if let (Some((_, _, front, speed)), Some((_, _, _, new)), Some(limit)) =
                        (row.before, row.after, row.limit)
                    {
                        let truck = demand[i][slots[i]].truck;
                        assert_eq!(
                            new,
                            crate::peak::motion::next_speed(
                                speed,
                                truck,
                                limit.front - front,
                                row.following
                            )
                        );
                        following |= row.following && limit.leader.is_some();
                        braking |= new < speed;
                    }
                }
            }
            Ok(a.iter().all(|side| side.counts[STEPS - 1].arrived == 100))
        },
    )?;
    assert!(following && braking);
    let report = follow::save(&dir, &tracks)?;
    for (i, side) in ["west", "east"].iter().copied().enumerate() {
        let path = dir.join(format!("{side}.jsonl"));
        let bytes = fs::read(&path)?;
        let lines = std::str::from_utf8(&bytes)?
            .lines()
            .map(serde_json::from_str)
            .collect::<Result<Vec<Value>, _>>()?;
        let route = nets[i].route(tracks[i].slot);
        assert_eq!(report[side]["slot"], slots[i]);
        assert_eq!(report[side]["birth"]["route"], route);
        assert_eq!(report[side]["matched"], lines.len());
        assert_eq!(report[side]["bytes"], bytes.len());
        assert_eq!(lines[0]["tick"], STEPS);
        assert_eq!(lines[0]["event"], "wait");
        assert_eq!(lines.iter().filter(|v| v["event"] == "admit").count(), 1);
        assert_eq!(
            lines.iter().filter(|v| v["event"] == "transfer").count(),
            nets[i].paths[route].len() - 1
        );
        assert_eq!(lines.last().ok_or("No exit")?["event"], "exit");
    }
    assert!(follow::save(&dir, &tracks).is_err());
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn follow_rejects_invalid_selection_missing_decisions_and_first_difference() -> Test {
    let dir = std::env::temp_dir().join(format!("day-follow-diff-{}", Uuid::now_v7()));
    assert!(follow_day(&dir, [117_000, 0]).is_err());
    assert!(follow_day(&dir, [0, 114_000]).is_err());
    assert!(!dir.exists());
    fs::create_dir(&dir)?;
    let net = Network::new(true)?;
    let mut track = follow::Track::new(
        &net,
        &DemandEvent {
            second: 0,
            ..trip(true)
        },
    );
    let mut a = Batch::default();
    let mut b = Batch::default();
    assert!(track.compare(&dir, 0, &a, &b).is_err());
    a.decisions[0] = Some(crossing::waiting(0));
    b.decisions[0] = a.decisions[0];
    track.compare(&dir, 0, &a, &b)?;
    a.decisions[1] = a.decisions[0];
    assert!(track.compare(&dir, 1, &a, &b).is_err());
    let mismatch: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(mismatch["step"], 1);
    assert_eq!(mismatch["one_decision"]["event"], "wait");
    assert_eq!(mismatch["two_decision"], Value::Null);
    fs::remove_dir_all(dir)?;
    Ok(())
}

/// Both directions with short shores, real deck lengths, metering, mixed
/// passing permission and one watched driver on each side.
fn short_day() -> Result<([Network; 2], [Vec<DemandEvent>; 2]), String> {
    let mut nets = networks()?;
    for link in nets.iter_mut().flat_map(|net| &mut net.links) {
        if !link.key.contains(".deck.") {
            link.length = 45_000;
        }
    }
    let trips = [0, 1].map(|side| {
        (0..240)
            .map(|i| crossing::tests::event(side, i, i / 4, i % 7 == 0))
            .collect()
    });
    Ok((nets, trips))
}

/// Add everything the bridge reports in one second.
fn digest_second(digest: &mut Sha256, second: u32, out: &[Batch; 2]) -> Result<(), String> {
    for sub in 0..STEPS {
        let step = second as usize * STEPS + sub;
        digest.update(record::line(step, out, b"[]", None, None, None)?);
        for batch in out {
            let poses: BTreeSet<_> = batch
                .poses(sub)
                .iter()
                .map(|p| (p.vehicle, p.lane, p.front, p.speed))
                .collect();
            let passes: Vec<_> = batch.passes[sub]
                .iter()
                .map(|p| (p.vehicle, p.home, p.away, p.start, p.returning))
                .collect();
            let why = batch.decisions[sub].map(|d| {
                let limit = d.limit.map(|l| (l.front, l.reason, l.leader));
                (d.vehicle, d.event, d.before, d.after, d.following, limit)
            });
            digest.update(json!([poses, passes, why]).to_string());
        }
    }
    Ok(())
}

/// The expected digest came from the bridge's own movement code at 4804100,
/// before it became a client of the simulation.
#[test]
fn a_short_day_matches_the_original_movement_code() -> Test {
    let (nets, trips) = short_day()?;
    let roads = road_network(&nets)?;
    for workers in [1, 2] {
        let mut crossing = Crossing::new(&roads, &nets, &trips, crossing::Policy::Mixed)?;
        // Both of these drivers pass a truck.
        crossing.watch(0, 10);
        crossing.watch(1, 12);
        let mut out = <[Batch; 2]>::default();
        let mut digest = Sha256::new();
        for second in 0..=630 {
            crossing.second(&mut out, workers)?;
            digest_second(&mut digest, second, &out)?;
        }
        assert!(out.iter().all(|b| b.counts[STEPS - 1].arrived == 240));
        let mut hex = String::new();
        for byte in digest.finalize() {
            write!(hex, "{byte:02x}")?;
        }
        assert_eq!(
            hex,
            "76fd6979fbd0d2ff41aaa6079ab495689f9d35b1ebab5bd06823603247a93976"
        );
    }
    Ok(())
}
