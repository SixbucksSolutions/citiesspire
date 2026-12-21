use super::*;
use std::error::Error;
use uuid::Uuid;

type Test = Result<(), Box<dyn Error>>;

fn trip(west: bool) -> Request {
    Request {
        second: DAY - 1,
        direction: if west { "west" } else { "east" },
        slot: 0,
        truck: !west,
        vehicle: "vehicle_test".into(),
        driver: "citizen_test".into(),
    }
}

#[test]
fn midnight_release_uses_the_exact_last_substep() -> Test {
    let net = [Network::new(true)?, Network::new(false)?];
    let trips = [vec![trip(true)], vec![trip(false)]];
    let roads = || -> Result<_, String> {
        Ok([
            Road::new(&net[0], &trips[0], true)?,
            Road::new(&net[1], &trips[1], false)?,
        ])
    };
    let mut book = [Ledger::new(&net[0], 1), Ledger::new(&net[1], 1)];
    let mut end = None;
    let mut born = Vec::new();
    let dir = std::env::temp_dir().join(format!("day-test-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let file = dir.join("short.jsonl");
    let mut log = Log::with_limit(&file, MAX_LINES)?;
    let mut accepted = true;
    let report = paired(
        DAY - 1..DAY + 1100,
        roads()?,
        roads()?,
        Batch::run,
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
