use super::*;
use crate::day::{Counts, LaneChange, Pass, frame, policy_day, record};
use crate::workday::any_ids;
use std::error::Error;
use uuid::Uuid;

type Test = Result<(), Box<dyn Error>>;

#[test]
fn invalid_selections_do_not_create_a_directory() {
    let dir = std::env::temp_dir().join(format!("day-policy-{}", Uuid::now_v7()));
    for (mode, slot) in [
        ("unknown", None),
        ("toggle", None),
        ("mixed", Some(4)),
        ("all", Some(117001)),
    ] {
        assert!(policy_day(&dir, mode, slot).is_err());
    }
    assert!(!dir.exists());
}

#[test]
fn only_a_toggle_records_the_selected_slot_in_the_day() -> Test {
    for mode in ["mandatory", "all", "mixed", "toggle"] {
        let e = Experiment::new(mode, Some(7))?;
        let mut setup = json!({});
        e.configure(&mut setup);
        match mode {
            "mandatory" => assert_eq!(setup, json!({})),
            "toggle" => assert_eq!(setup["lane_policy"]["toggle_slot"], 7),
            _ => assert_eq!(
                setup["lane_policy"],
                json!({"mode":mode,"toggle_slot":null})
            ),
        }
        assert_eq!(e.policy.allows(true, 7), matches!(mode, "all" | "toggle"));
        assert_eq!(e.policy.allows(false, 7), mode == "all");
        assert_eq!(e.policy.allows(true, 9), mode == "all");
        assert_eq!(e.policy.allows(false, 8), mode != "mandatory");
    }
    Ok(())
}

#[test]
fn lane_event_alone_changes_turn_bytes_and_identifies_first_difference() -> Test {
    let dir = std::env::temp_dir().join(format!("day-lateral-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let mut one = [Batch::default(), Batch::default()];
    let two = [Batch::default(), Batch::default()];
    one[0].lateral[2].push(LaneChange {
        vehicle: 1,
        from: 3,
        to: 4,
        start: true,
    });
    let line = |pair| record::line(2, pair, b"[]", None, None, None);
    let a = line(&one)?;
    assert_ne!(a, line(&two)?);
    let parsed: Value = serde_json::from_slice(&a)?;
    assert_eq!(
        parsed["state"]["sample"]["lane_events"],
        json!([[[1, 3, 4, true]], []])
    );
    record::agree(&dir, 1, 1, &one, &two)?;
    assert!(record::agree(&dir, 2, 2, &one, &two).is_err());
    let difference: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(difference["step"], 2);
    assert_eq!(difference["one_lane_events"], json!([[1, 3, 4, true]]));
    fs::remove_dir_all(dir)?;
    Ok(())
}

fn demand_events() -> [Vec<DemandEvent>; 2] {
    [
        (0..2)
            .map(|slot| DemandEvent {
                slot,
                second: 0,
                direction: "west",
                truck: slot == 0,
                driver: any_ids(slot).1,
                vehicle: any_ids(slot).0,
            })
            .collect(),
        vec![],
    ]
}

#[test]
fn future_return_deadline_is_compared_before_the_poses_diverge() -> Test {
    let dir = std::env::temp_dir().join(format!("day-reservation-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let mut one = [Batch::default(), Batch::default()];
    let mut two = [Batch::default(), Batch::default()];
    let pass = Pass {
        vehicle: 7,
        home: 3,
        away: 4,
        start: 0,
        returning: 422,
    };
    one[0].passes[1].push(pass);
    two[0].passes[1].push(Pass {
        returning: 423,
        ..pass
    });
    assert!(record::agree(&dir, 1, 1, &one, &two).is_err());
    let difference: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(difference["one_passes"][0][4], 422);
    assert_eq!(difference["two_passes"][0][4], 423);
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn deck_view_counts_the_committed_lane_once() -> Test {
    let nets = [Network::new(true)?, Network::new(false)?];
    let net = &nets[0];
    let link = net.paths[net.route(2)][1];
    let away = Pose {
        vehicle: 1,
        lane: link,
        front: 123_000,
        speed: 1250,
    };
    let west = Counts {
        requested: 1,
        active: 1,
        ..Counts::default()
    };
    let view = frame(1, [west, Counts::default()], 0, [&[away], &[]], &nets)?;
    assert_eq!(view["flow"][0][1][0], json!([0, 0]));
    assert_eq!(view["flow"][0][2][0], json!([1, 0]));
    assert_eq!(view["link_counts"][0][link], json!([1, 0]));
    Ok(())
}

#[test]
fn matched_trip_measures_and_camera_reconcile_with_the_day() -> Test {
    let dir = std::env::temp_dir().join(format!("day-measures-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let nets = [Network::new(true)?, Network::new(false)?];
    let req = demand_events();
    let net = &nets[0];
    let from = net.paths[net.route(1)][1];
    let to = net.paths[net.route(2)][1];
    // Short synthetic observation, with one queued step, a round trip
    // into the next lane, two braking episodes and a stopped pose.
    let mut batch = [Batch::default(), Batch::default()];
    let west = &mut batch[0];
    for (tick, speed) in [0, 6, 5, 4, 4, 3, 0, 0].into_iter().enumerate() {
        match tick {
            0 => west.changes.push(Event::Admit(0)),
            1 => west.changes.push(Event::Admit(1)),
            7 => west.changes.extend([Event::Exit(0), Event::Exit(1)]),
            _ => {}
        }
        if tick < 7 {
            west.bodies.push(Pose {
                vehicle: 0,
                lane: from,
                front: 20_000,
                speed: 5,
            });
            if tick > 0 {
                let link = if (3..=4).contains(&tick) { to } else { from };
                west.bodies.push(Pose {
                    vehicle: 1,
                    lane: link,
                    front: 1000,
                    speed,
                });
            }
        }
        west.counts[tick] = Counts {
            offmap: usize::from(tick == 0),
            waiting: usize::from(tick == 0 || tick == 6),
            ..Counts::default()
        };
        west.ends[tick] = (west.bodies.len(), west.changes.len());
    }
    for (tick, a, b, start) in [
        (2, from, to, true),
        (3, from, to, false),
        (4, to, from, true),
        (5, to, from, false),
    ] {
        west.lateral[tick].push(LaneChange {
            vehicle: 1,
            from: a,
            to: b,
            start,
        });
    }
    let mut e = Experiment::new("toggle", Some(1))?;
    for tick in 0..8 {
        e.observe(tick, tick == 7, [&batch, &batch], &nets, &req)?;
    }
    let receipt = e.save(&dir, &nets, &req)?;
    let file = dir.join("policy.json");
    let bytes = fs::read(&file)?;
    assert_eq!(receipt["bytes"], bytes.len());
    assert_eq!(receipt["waiting_steps"], json!([2, 0]));
    assert_eq!(receipt["offmap_steps"], json!([1, 0]));
    let data: Value = serde_json::from_slice(&bytes)?;
    assert_eq!(
        data["trips"][0][1],
        json!([0, 1, 7, 2, 4, 2, 1, false, net.route(1), true])
    );
    assert_eq!(data["trajectory"][2], json!([3, to, 1000, 4]));
    assert_eq!(data["samples"], json!([[8, 0, 0, 0, 0]]));
    assert_eq!(data["truck"].as_array().map(Vec::len), Some(4));
    assert_eq!(data["truck"][3], json!([5, 0, from, 20_000, 5]));
    assert!(store(&file, b"overwrite").is_err());
    assert_eq!(fs::read(&file)?, bytes);
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn unfinished_trips_and_worker_sidecar_mismatch_are_retained() -> Test {
    let dir = std::env::temp_dir().join(format!("day-unfinished-{}", Uuid::now_v7()));
    fs::create_dir(&dir)?;
    let nets = [Network::new(true)?, Network::new(false)?];
    let req = demand_events();
    let mut batch = [Batch::default(), Batch::default()];
    batch[0].counts[0] = Counts {
        offmap: 2,
        waiting: 2,
        ..Counts::default()
    };
    let mut e = Experiment::new("mandatory", None)?;
    e.observe(0, true, [&batch, &batch], &nets, &req)?;
    e.runs[1].sides[0].motion[0].starts = 1;
    assert!(e.save(&dir, &nets, &req).is_err());
    assert!(!dir.join("policy.json").exists());
    let one: Value = serde_json::from_slice(&fs::read(dir.join("one-policy-difference.json"))?)?;
    assert_eq!(
        one["trips"][0][0],
        json!([0, null, null, 0, 0, 1, 0, true, nets[0].route(0), false])
    );
    assert!(dir.join("two-policy-difference.json").exists());
    fs::remove_dir_all(dir)?;
    Ok(())
}
