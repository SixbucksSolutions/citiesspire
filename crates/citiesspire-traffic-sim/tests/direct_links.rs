//! Traffic-engine tests with hand-authored demand and no generator.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Lane, Link, Node, RoadNetwork, RunRules, SimulationRun, TripKey, TripProposal, VehicleTrip,
    admission::Status, motion::safe_speed,
};
use serde_json::json;

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;

const SEED: i64 = 42;

fn rules() -> RunRules {
    RunRules {
        world: "sample".into(),
        sources: ["residents".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        vehicles: Default::default(),
        travelers: Default::default(),
    }
}

fn link(key: &str, from: &str, to: &str) -> Link {
    Link {
        key: key.into(),
        from: from.into(),
        to: to.into(),
        length_mm: 30_000,
        lanes: Lane::numbered(1),
    }
}

/// Every place in the tests exists. Links decide what is reachable.
fn network(links: Vec<Link>) -> Result<RoadNetwork, String> {
    let nodes = ["home", "school", "factory", "clinic"]
        .map(|key| Node { key: key.into() })
        .into();
    RoadNetwork::new(nodes, links)
}

fn road() -> Link {
    link("oak", "home", "school")
}

fn trip(key: &str, kind: &str, at: u32) -> TripProposal {
    TripProposal {
        id: TripKey {
            source: "residents".into(),
            key: key.into(),
        },
        trip: VehicleTrip {
            origin: "home".into(),
            destination: "school".into(),
            desired_departure_time: at,
            vehicle_type: kind.into(),
            vehicle_id: None,
            traveler_ids: vec![],
        },
    }
}

#[test]
fn mixed_queue_respects_gap_and_preserves_identity_from_creation() -> TestResult {
    let a = trip("a", "truck", 0);
    let b = trip("b", "car", 2);
    let net = network(vec![road()])?;
    let mut run = SimulationRun::new(&net, rules(), SEED)?;
    run.submit([a, b.clone(), b])?;
    let mut ids = vec![];
    let mut exits = vec![];
    for step in 0..200 {
        let frame = run.advance(1)?;
        let created = frame["creations"].as_array().ok_or("Missing creations")?;
        if step == 0 || step == 2 {
            assert_eq!(created.len(), 1);
            assert_eq!(created[0]["created_tick"], 0);
            assert_eq!(created[0]["created_substep"], step);
            ids.push(created[0]["id"].clone());
        } else {
            assert!(created.is_empty());
        }
        if step == 2 {
            assert_eq!(frame["outcomes"][1]["status"], "waiting");
            assert_eq!(frame["outcomes"][1]["vehicle_id"], ids[1]);
        }
        let vehicles = frame["vehicles"].as_array().ok_or("Missing vehicles")?;
        if let [truck, car] = vehicles.as_slice() {
            let gap = truck["front_mm"].as_i64().ok_or("truck")?
                - 12_000
                - car["front_mm"].as_i64().ok_or("car")?;
            assert!(gap >= 2000);
        }
        for id in frame["arrivals"].as_array().ok_or("Missing arrivals")? {
            if exits.is_empty() {
                // The leader's rear travels 30 m at 1,250 mm per movement.
                assert_eq!(step + 1, 24);
            }
            exits.push(id.clone());
        }
        if run.finished() {
            break;
        }
    }
    assert!(run.finished());
    assert_eq!(ids.len(), 2);
    assert_eq!(ids, exits);
    Ok(())
}

#[test]
fn disconnected_destination_never_creates_a_vehicle() -> TestResult {
    let mut plan = trip("a", "car", 0);
    plan.trip.destination = "factory".into();
    // Both places are known to the run. No link joins them.
    let net = network(vec![road(), link("elm", "clinic", "factory")])?;
    let mut run = SimulationRun::new(&net, rules(), SEED)?;
    run.submit([plan])?;
    let frame = run.advance(1)?;
    assert_eq!(frame["creations"], json!([]));
    assert_eq!(frame["outcomes"][0]["reason"], "invalid_destination");
    assert!(run.finished());
    Ok(())
}

#[test]
fn new_run_isolated_from_a_failed_step_and_existing_ids_are_never_recreated() -> TestResult {
    let mut s = rules();
    let id = "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e";
    s.vehicles.insert(id.into(), "car".into());
    let mut a = trip("a", "car", 0);
    a.trip.vehicle_id = Some(id.into());
    let net = network(vec![road()])?;
    let mut run = SimulationRun::new(&net, s, SEED)?;
    run.submit([a])?;
    let mut restored = SimulationRun::restore(&net, run.checkpoint())?;
    assert!(run.advance(3).is_err());
    assert_eq!(run.outcomes().count(), 0);
    let frame = run.advance(1)?;
    assert_eq!(frame, restored.advance(2)?);
    assert_eq!(frame["creations"], json!([]));
    assert_eq!(frame["vehicles"][0]["vehicle_id"], id);
    assert_eq!(
        run.outcomes().next().ok_or("Missing outcome")?.status,
        Status::Admitted(0)
    );
    Ok(())
}

#[test]
fn validate_physical_inputs_and_avoid_negative_wrap() -> TestResult {
    assert_eq!(safe_speed(-1), 0);
    assert_eq!(safe_speed(i32::MIN), 0);
    assert_eq!(safe_speed(0), 0);
    for length_mm in [11_999, i32::MAX] {
        let net = network(vec![Link {
            length_mm,
            ..road()
        }])?;
        assert!(SimulationRun::new(&net, rules(), SEED).is_err());
    }
    let net = network(vec![road()])?;
    let mut bus = rules();
    bus.vehicle_types.insert("bus".into());
    assert!(SimulationRun::new(&net, bus, SEED).is_err());
    assert!(SimulationRun::new(&net, rules(), 1 << 53).is_err());
    Ok(())
}

#[test]
fn a_network_describes_roads_that_runs_refuse_to_oversimplify() -> TestResult {
    let two_lanes = Link {
        lanes: Lane::numbered(2),
        ..road()
    };
    for (links, reason) in [
        (vec![], "at least one link"),
        (vec![two_lanes], "several lanes"),
        (
            vec![road(), link("elm", "home", "clinic")],
            "starts more than one link",
        ),
        (
            vec![road(), link("elm", "school", "clinic")],
            "leads into another link",
        ),
        (
            vec![link("ring", "home", "home")],
            "leads into another link",
        ),
    ] {
        let net = network(links)?;
        let error =
            SimulationRun::new(&net, rules(), SEED).expect_err("accepted unsupported roads");
        assert!(error.contains(reason), "{error}");
    }
    Ok(())
}

#[test]
fn a_two_way_street_is_two_independent_links() -> TestResult {
    let net = network(vec![road(), link("oak.back", "school", "home")])?;
    let mut back = trip("b", "car", 0);
    back.trip.origin = "school".into();
    back.trip.destination = "home".into();
    let mut run = SimulationRun::new(&net, rules(), SEED)?;
    run.submit([trip("a", "car", 0), back])?;
    let mut exits = 0;
    while !run.finished() {
        exits += run.advance(2)?["arrivals"].as_array().map_or(0, Vec::len);
    }
    assert_eq!(exits, 2);
    Ok(())
}

#[test]
fn each_vehicle_follows_its_own_link_when_keys_and_origins_sort_differently() -> TestResult {
    let long = Link {
        length_mm: 60_000,
        ..link("a", "home", "school")
    };
    let net = network(vec![long, link("b", "clinic", "factory")])?;
    let mut short_trip = trip("b", "car", 0);
    short_trip.trip.origin = "clinic".into();
    short_trip.trip.destination = "factory".into();
    for workers in [1, 2] {
        let mut run = SimulationRun::new(&net, rules(), SEED)?;
        run.submit([trip("a", "car", 0), short_trip.clone()])?;
        let mut exits = vec![];
        for step in 0.. {
            if run.finished() {
                break;
            }
            let turn = run.advance(workers)?;
            if step == 0 {
                assert_eq!(turn["vehicles"][0]["origin"], "clinic");
                assert_eq!(turn["vehicles"][1]["origin"], "home");
            }
            if turn["arrivals"].as_array().is_some_and(|a| !a.is_empty()) {
                exits.push(step);
            }
        }
        // ceil(30,000 / 1,429) = 21 movements and ceil(60,000 / 1,429) = 42.
        assert_eq!(exits, [20, 41]);
    }
    Ok(())
}

#[test]
fn a_network_rejects_roads_that_make_no_sense() {
    let bad_lanes = |numbers: &[u8]| Link {
        lanes: numbers.iter().map(|&number| Lane { number }).collect(),
        ..road()
    };
    for links in [
        vec![road(), road()],
        vec![link("oak", "home", "nowhere")],
        vec![link("oak tree", "home", "school")],
        vec![Link {
            length_mm: 0,
            ..road()
        }],
        vec![Link {
            length_mm: -1,
            ..road()
        }],
        vec![bad_lanes(&[])],
        vec![bad_lanes(&[0])],
        vec![bad_lanes(&[2, 1])],
        vec![bad_lanes(&[1, 1])],
    ] {
        assert!(network(links).is_err());
    }
    let home = || Node { key: "home".into() };
    assert!(RoadNetwork::new(vec![home(), home()], vec![]).is_err());
    assert!(RoadNetwork::new(vec![Node { key: "".into() }], vec![]).is_err());
}

#[test]
fn network_id_follows_the_roads_and_nothing_else() -> TestResult {
    let (oak, elm) = (road(), link("elm", "clinic", "factory"));
    let net = network(vec![oak.clone(), elm.clone()])?;
    assert_eq!(net, network(vec![elm.clone(), oak.clone()])?);
    // Computed independently with Python's hashlib.blake2s and uuid.
    assert_eq!(net.id(), "network_60ba2cb5-03a0-4833-aaaf-d5ab0c5540fb");
    for changed in [
        Link {
            length_mm: 30_001,
            ..oak.clone()
        },
        Link {
            lanes: Lane::numbered(2),
            ..oak.clone()
        },
        Link {
            to: "factory".into(),
            ..oak.clone()
        },
        Link {
            key: "ash".into(),
            ..oak
        },
    ] {
        assert_ne!(net.id(), network(vec![changed, elm.clone()])?.id());
    }
    Ok(())
}

#[test]
fn runs_share_a_network_and_their_ids_never_reach_the_turns() -> TestResult {
    let net = network(vec![road()])?;
    let play = |seed| -> TestResult<(String, Vec<serde_json::Value>)> {
        let mut run = SimulationRun::new(&net, rules(), seed)?;
        assert_eq!(run.seed(), seed);
        assert_eq!(run.network().id(), net.id());
        run.submit([trip("a", "car", 0), trip("b", "car", 0)])?;
        let mut turns = vec![];
        while !run.finished() {
            turns.push(run.advance(1)?);
        }
        Ok((run.id().to_owned(), turns))
    };
    let (first, turns) = play(SEED)?;
    let (second, again) = play(SEED)?;
    assert_ne!(first, second);
    assert_eq!(turns, again);
    for id in [&first, &second] {
        let id = uuid::Uuid::parse_str(id.strip_prefix("run_").ok_or("Missing prefix")?)?;
        assert_eq!(id.get_version_num(), 7);
    }
    let text = serde_json::to_string(&turns)?;
    assert!(!text.contains("run_") && !text.contains("network_"));
    // Another seed gives other vehicles on the same roads.
    let (_, other) = play(SEED + 1)?;
    assert_ne!(
        turns[0]["creations"][0]["id"],
        other[0]["creations"][0]["id"]
    );
    Ok(())
}

#[test]
fn a_restored_run_is_a_new_run_on_the_same_network() -> TestResult {
    let net = network(vec![road()])?;
    let mut run = SimulationRun::new(&net, rules(), SEED)?;
    run.submit([trip("a", "car", 0)])?;
    run.advance(1)?;
    let restored = SimulationRun::restore(&net, run.checkpoint())?;
    assert_ne!(run.id(), restored.id());
    assert_eq!(run.seed(), restored.seed());
    let same_roads = network(vec![road()])?;
    assert!(SimulationRun::restore(&same_roads, run.checkpoint()).is_ok());
    let longer = network(vec![Link {
        length_mm: 40_000,
        ..road()
    }])?;
    assert!(SimulationRun::restore(&longer, run.checkpoint()).is_err());
    Ok(())
}

#[test]
fn dividing_a_submission_changes_nothing() -> TestResult {
    let net = network(vec![road()])?;
    let mut changed = trip("b", "car", 1);
    changed.trip.vehicle_type = "truck".into();
    // An exact retry of "a", and two versions of "b" that conflict.
    let trips = [
        trip("a", "car", 0),
        trip("b", "car", 1),
        trip("c", "car", 1),
        trip("a", "car", 0),
        changed,
        trip("b", "car", 1),
    ];
    let mut whole = SimulationRun::new(&net, rules(), SEED)?;
    whole.submit(trips.clone())?;
    let mut parts = SimulationRun::new(&net, rules(), SEED)?;
    for one in trips.into_iter().rev() {
        parts.submit([one])?;
    }
    while !whole.finished() {
        assert_eq!(whole.advance(1)?, parts.advance(1)?);
    }
    assert!(parts.finished());
    assert_eq!(
        whole.outcomes().map(|o| o.status).collect::<Vec<_>>(),
        [
            Status::Admitted(0),
            Status::Rejected("conflicting_key"),
            Status::Admitted(5)
        ]
    );
    Ok(())
}

#[test]
fn a_failed_submission_leaves_the_run_unchanged() -> TestResult {
    let net = network(vec![road()])?;
    let mut run = SimulationRun::new(&net, rules(), SEED)?;
    run.submit([trip("a", "car", 0)])?;
    assert!(
        run.submit([trip("b", "car", 0), trip("", "car", 0)])
            .is_err()
    );
    let turn = run.advance(1)?;
    assert_eq!(turn["outcomes"].as_array().map(Vec::len), Some(1));
    // VehicleTrip v1 closes its batch at the first movement.
    assert!(run.submit([trip("c", "car", 9)]).is_err());
    assert_eq!(run.outcomes().count(), 1);
    Ok(())
}
