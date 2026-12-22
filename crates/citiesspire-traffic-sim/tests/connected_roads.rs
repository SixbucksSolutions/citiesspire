//! Traffic on a small highway: two lanes, an on-ramp, an exit and a separate
//! street. None of it resembles the Bay Bridge.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Connection, Gate, Lane, Link, LinkId, Movement, Node, NodeId, Passing, RoadNetwork, RunRules,
    SimulationRun, TripKey, TripProposal, VehicleTrip, admission::Status, traffic::Event,
};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;

/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = "highway";

const TRIPS: u32 = 84;
/// Every case here clears well within this many movements.
const LIMIT: u32 = 12_000;

fn highway() -> Result<RoadNetwork, String> {
    let link = |key: &str, from: &str, to: &str, metres: i32, lanes| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm: metres * 1_000,
        lanes: Lane::numbered(lanes),
    };
    let join = |from_link: &str, from_lane, to_link: &str, to_lane| Connection {
        from_link: LinkId::named(MAP, from_link),
        from_lane,
        to_link: LinkId::named(MAP, to_link),
        to_lane,
    };
    RoadNetwork::connected(
        [
            "north", "ramp", "merge", "split", "south", "town", "farm", "mill",
        ]
        .map(|name| Node::named(MAP, name))
        .into(),
        vec![
            link("a.approach", "north", "merge", 400, 2),
            link("b.onramp", "ramp", "merge", 200, 1),
            link("c.middle", "merge", "split", 1_500, 2),
            link("d.onward", "split", "south", 400, 2),
            link("e.offramp", "split", "town", 200, 1),
            link("f.street", "farm", "mill", 300, 1),
        ],
        vec![
            join("a.approach", 1, "c.middle", 1),
            join("a.approach", 2, "c.middle", 2),
            join("b.onramp", 1, "c.middle", 2),
            join("c.middle", 1, "d.onward", 1),
            join("c.middle", 2, "d.onward", 2),
            join("c.middle", 2, "e.offramp", 1),
        ],
    )
}

fn rules() -> RunRules {
    RunRules {
        world: "highway".into(),
        sources: ["people".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        ..Default::default()
    }
}

fn trip(key: &str, from: &str, to: &str, truck: bool, at: u32) -> TripProposal {
    TripProposal {
        id: TripKey {
            source: "people".into(),
            key: key.into(),
        },
        trip: VehicleTrip {
            origin: from.into(),
            destination: to.into(),
            vehicle_type: if truck { "truck" } else { "car" }.into(),
            desired_departure_time: at,
            vehicle_id: None,
            traveler_ids: vec![],
        },
    }
}

/// A busy stretch from every origin to everywhere it can reach.
fn busy() -> Vec<TripProposal> {
    let ways = [
        ("north", "south"),
        ("ramp", "south"),
        ("north", "town"),
        ("farm", "mill"),
        ("ramp", "town"),
        ("north", "south"),
        // Starts partway along, where traffic may already be passing.
        ("merge", "south"),
    ];
    (0..TRIPS)
        .map(|i| {
            let (from, to) = ways[i as usize % ways.len()];
            trip(&format!("{i:03}"), from, to, i % 9 == 0, i * 7)
        })
        .collect()
}

#[test]
fn everyone_arrives_and_nobody_touches() -> TestResult {
    let net = highway()?;
    let mut run = SimulationRun::new(&net, rules(), 42)?;
    run.submit(busy())?;
    let lanes: Vec<_> = run.lanes().map(|l| (l.link.label(), l.lane)).collect();
    let mut length = BTreeMap::new();
    let mut arrived = 0;
    let mut shared = false;
    while !run.finished() {
        assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
        let turn = run.step(1)?.clone();
        for event in &turn.events {
            if let Event::Admit(number) = event {
                let (key, _) = run.on_road(*number).ok_or("Unknown entry")?;
                let trip = run.trip(key).ok_or("Unknown trip")?;
                let truck = trip.vehicle_type == "truck";
                length.insert(*number, if truck { 12_000 } else { 4_500 });
            }
        }
        // Consecutive vehicles in a lane keep their gap, listed front to back.
        for pair in turn.vehicles.windows(2) {
            if pair[0].lane == pair[1].lane {
                let rear = pair[0].front - length[&pair[0].vehicle];
                assert!(pair[1].front <= rear - 2_000, "At {}", turn.step);
            }
        }
        let middle: BTreeSet<_> = turn
            .vehicles
            .iter()
            .filter(|p| lanes[p.lane].0 == "c.middle")
            .map(|p| lanes[p.lane].1)
            .collect();
        shared |= middle.len() == 2;
        arrived += turn.arrivals.len();
    }
    assert_eq!((length.len(), arrived), (TRIPS as usize, TRIPS as usize));
    assert!(shared, "Both middle lanes carry traffic");
    Ok(())
}

/// Every movement, and the final description of every trip.
fn play(mut workers: usize, restore: bool, rules: &RunRules) -> TestResult<(Vec<Movement>, Value)> {
    let net = highway()?;
    let mut run = SimulationRun::new(&net, rules.clone(), 42)?;
    run.submit(busy())?;
    let mut out = vec![];
    while !run.finished() {
        assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
        out.push(run.step(workers)?.clone());
        if restore && out.len() % 53 == 0 {
            run = SimulationRun::restore(&net, run.checkpoint())?;
            workers = 3 - workers;
        }
    }
    Ok((out, run.advance(workers)?))
}

fn controlled() -> RunRules {
    let gate = |nodes: &[&str], cars_per_hour| Gate {
        nodes: nodes.iter().map(|n| NodeId::named(MAP, n)).collect(),
        cars_per_hour,
    };
    RunRules {
        passing: Passing::Everyone,
        entry_gates: vec![gate(&["north", "ramp"], 6_000)],
        exit_gates: vec![gate(&["south", "town"], 1_200), gate(&["mill"], 600)],
        ..rules()
    }
}

#[test]
fn workers_and_restore_never_change_a_turn() -> TestResult {
    for rules in [rules(), controlled()] {
        let expected = play(1, false, &rules)?;
        for (workers, restore) in [(2, false), (1, true), (2, true)] {
            assert!(play(workers, restore, &rules)? == expected);
        }
    }
    Ok(())
}

#[test]
fn a_slow_exit_backs_traffic_up_past_the_merge() -> TestResult {
    let net = highway()?;
    let run = SimulationRun::new(&net, controlled(), 42)?;
    let lanes: Vec<_> = run.lanes().map(|l| l.link.label()).collect();
    let (turns, _) = play(1, false, &controlled())?;
    let stopped: BTreeSet<_> = turns
        .iter()
        .flat_map(|turn| &turn.vehicles)
        .filter(|p| p.speed == 0)
        .map(|p| lanes[p.lane].as_str())
        .collect();
    for turn in &turns {
        let still = turn.vehicles.iter().filter(|p| p.speed == 0).count();
        assert_eq!(turn.stopped, still);
    }
    let last = turns.last().ok_or("No turns")?.step;
    for link in ["d.onward", "c.middle", "b.onramp"] {
        assert!(stopped.contains(link), "{link} never queued");
    }
    // Trucks count twice at the shared exit gate.
    let through: u32 = busy()
        .iter()
        .filter(|t| t.trip.destination != "mill".into())
        .map(|t| if t.trip.vehicle_type == "truck" { 2 } else { 1 })
        .sum();
    assert!(last >= (through - 2) * 3_600 * 12 / 1_200);
    Ok(())
}

#[test]
fn one_gate_serves_the_earliest_trip_with_room() -> TestResult {
    let net = highway()?;
    let slow = RunRules {
        entry_gates: vec![Gate {
            nodes: ["north", "ramp"].map(|n| NodeId::named(MAP, n)).into(),
            cars_per_hour: 3_600,
        }],
        ..rules()
    };
    let mut run = SimulationRun::new(&net, slow, 42)?;
    run.submit([
        trip("c", "north", "south", false, 0),
        trip("a", "ramp", "south", true, 0),
        trip("b", "ramp", "south", false, 0),
        trip("d", "farm", "mill", false, 0),
    ])?;
    while !run.finished() {
        run.advance(1)?;
    }
    // One car a second, and the truck uses two seconds. The street is free.
    // Both waiting cars then follow, whichever has room first.
    let entered: Vec<_> = run.outcomes().map(|o| o.status).collect();
    assert_eq!(entered[0], Status::Admitted(0));
    assert_eq!(entered[3], Status::Admitted(0));
    let mut others = [&entered[1], &entered[2]].map(|s| match s {
        Status::Admitted(at) => *at,
        _ => u32::MAX,
    });
    others.sort_unstable();
    assert_eq!(others, [24, 36]);
    Ok(())
}

#[test]
fn only_cars_with_permission_pass_a_truck() -> TestResult {
    let net = RoadNetwork::new(
        ["x", "y"].map(|name| Node::named(MAP, name)).into(),
        vec![Link {
            id: LinkId::named(MAP, "long"),
            name: Some("long".into()),
            from: NodeId::named(MAP, "x"),
            to: NodeId::named(MAP, "y"),
            length_mm: 4_000_000,
            lanes: Lane::numbered(2),
        }],
    )?;
    let passers = |passing| -> TestResult<BTreeSet<String>> {
        let mut run = SimulationRun::new(&net, RunRules { passing, ..rules() }, 42)?;
        let trips = (0..12).map(|i| trip(&format!("{i:02}"), "x", "y", i % 4 == 0, i * 24));
        run.submit(trips)?;
        let mut out = BTreeSet::new();
        let mut half_changes = 0;
        while !run.finished() {
            assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
            let changes = run.step(1)?.lane_changes.clone();
            half_changes += changes.len();
            for change in changes {
                let (key, _) = run.on_road(change.vehicle).ok_or("Unknown passer")?;
                out.insert(key.key.clone());
            }
        }
        // A pass starts and finishes one change out and one change back.
        assert_eq!(half_changes % 4, 0);
        Ok(out)
    };
    assert!(passers(Passing::Nobody)?.is_empty());
    let everyone = passers(Passing::Everyone)?;
    let first = everyone.first().ok_or("Nobody passed")?.clone();
    let only = TripKey {
        source: "people".into(),
        key: first.clone(),
    };
    assert_eq!(passers(Passing::Only([only].into()))?, [first].into());
    Ok(())
}

#[test]
fn a_turn_names_links_and_lanes() -> TestResult {
    let net = highway()?;
    let mut run = SimulationRun::new(&net, rules(), 42)?;
    run.submit([trip("a", "ramp", "town", false, 0)])?;
    let turn = run.advance(1)?;
    assert_eq!(turn["schema"], "citiesspire.road-step.v2");
    assert_eq!(turn["vehicles"][0]["link"], "b.onramp");
    assert_eq!(turn["vehicles"][0]["lane"], 1);
    assert_eq!(
        turn["vehicles"][0]["vehicle_id"],
        turn["creations"][0]["id"]
    );
    assert_eq!(turn["lane_changes"], serde_json::json!([]));
    Ok(())
}

#[test]
fn bad_gates_are_refused() -> TestResult {
    let net = highway()?;
    let gate = |nodes: &[&str], cars_per_hour| Gate {
        nodes: nodes.iter().map(|n| NodeId::named(MAP, n)).collect(),
        cars_per_hour,
    };
    for gates in [
        vec![gate(&["south"], 0)],
        vec![gate(&[], 100)],
        vec![gate(&["nowhere"], 100)],
        vec![gate(&["merge"], 100), gate(&["merge"], 200)],
    ] {
        let entry = RunRules {
            entry_gates: gates.clone(),
            ..rules()
        };
        let exit = RunRules {
            exit_gates: gates,
            ..rules()
        };
        assert!(SimulationRun::new(&net, entry, 42).is_err());
        assert!(SimulationRun::new(&net, exit, 42).is_err());
    }
    Ok(())
}

#[test]
fn skipping_an_empty_road_changes_nothing_later() -> TestResult {
    let net = highway()?;
    let start = || -> TestResult<SimulationRun<'_>> {
        let mut run = SimulationRun::new(&net, controlled(), 42)?;
        run.submit([
            trip("a", "ramp", "town", false, 0),
            trip("b", "north", "south", true, 3_000),
            trip("c", "north", "south", false, 3_000),
        ])?;
        Ok(run)
    };
    let (mut walked, mut skipped) = (start()?, start()?);
    assert!(skipped.skip_to(1).is_err(), "Trip a is due");
    while skipped.on_road(0).is_some() || skipped.next_step() == Some(0) {
        assert!(skipped.next_step() < Some(3_000));
        assert_eq!(walked.step(1)?, skipped.step(1)?);
    }
    assert!(skipped.skip_to(3_001).is_err(), "Trips b and c are due");
    assert!(skipped.skip_to(0).is_err(), "The clock never goes back");
    skipped.skip_to(3_000)?;
    while walked.next_step() < Some(3_000) {
        walked.step(1)?;
    }
    while !walked.finished() {
        assert!(walked.next_step() < Some(LIMIT), "Traffic never cleared");
        assert_eq!(walked.advance(1)?, skipped.advance(2)?);
    }
    assert!(skipped.finished());
    Ok(())
}

#[test]
fn skipping_settles_trips_like_the_movements_it_replaces() -> TestResult {
    let net = highway()?;
    let mut run = SimulationRun::new(&net, rules(), 42)?;
    run.submit([trip("a", "farm", "mill", false, 100)])?;
    run.skip_to(50)?;
    assert_eq!(run.outcomes().count(), 1);
    // Too late to change a trip that movement 0 would have reported.
    assert!(run.submit([trip("a", "farm", "mill", false, 120)]).is_err());
    assert_eq!(run.submissions().len(), 1);
    Ok(())
}

#[test]
fn a_driver_keeps_the_gap_behind_a_trip_that_starts_ahead() -> TestResult {
    let link = |key: &str, from: &str, to: &str, length_mm| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm,
        lanes: Lane::numbered(1),
    };
    let net = RoadNetwork::connected(
        ["x", "m", "y"].map(|name| Node::named(MAP, name)).into(),
        vec![link("a", "x", "m", 100_000), link("b", "m", "y", 48_000)],
        vec![Connection {
            from_link: LinkId::named(MAP, "a"),
            from_lane: 1,
            to_link: LinkId::named(MAP, "b"),
            to_lane: 1,
        }],
    )?;
    for offset in (0..900).step_by(20) {
        let slow = RunRules {
            exit_gates: vec![Gate {
                nodes: [NodeId::named(MAP, "y")].into(),
                cars_per_hour: 300,
            }],
            ..rules()
        };
        let mut run = SimulationRun::new(&net, slow, 42)?;
        run.submit((0..14).map(|i| trip(&format!("{i:02}"), "m", "y", i % 2 == 0, 30 * i)))?;
        run.submit([trip("through", "x", "y", false, offset)])?;
        while !run.finished() {
            assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
            let turn = run.step(1)?.clone();
            // Lane 0 is the second link, which moves first.
            let ahead = turn.vehicles.iter().rfind(|p| p.lane == 0);
            let behind = turn.vehicles.iter().find(|p| p.lane == 1);
            if let (Some(ahead), Some(behind)) = (ahead, behind) {
                let (key, _) = run.on_road(ahead.vehicle).ok_or("Unknown vehicle")?;
                let truck = run.trip(key).ok_or("Unknown trip")?.vehicle_type == "truck";
                let rear = 100_000 + ahead.front - if truck { 12_000 } else { 4_500 };
                assert!(behind.front <= rear - 2_000, "At {}", turn.step);
            }
        }
    }
    Ok(())
}

#[test]
fn one_exit_gate_spans_roads_that_never_meet() -> TestResult {
    let net = highway()?;
    let shared = RunRules {
        exit_gates: vec![Gate {
            nodes: ["mill", "town"].map(|n| NodeId::named(MAP, n)).into(),
            cars_per_hour: 720,
        }],
        ..rules()
    };
    let mut run = SimulationRun::new(&net, shared, 42)?;
    run.submit((0..4).flat_map(|i| {
        [
            // The street is shorter, so its cars reach the gate together with
            // those from the ramp.
            trip(&format!("a{i}"), "farm", "mill", false, 1_120 + i * 30),
            trip(&format!("b{i}"), "ramp", "town", false, i * 30),
        ]
    }))?;
    let mut exits = vec![];
    while !run.finished() {
        assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
        let turn = run.step(2)?;
        exits.extend(turn.arrivals.iter().map(|_| turn.step));
    }
    // One car per 60 movements, whichever road it comes from.
    assert_eq!(exits.len(), 8);
    assert!(exits.windows(2).all(|w| w[1] - w[0] >= 60), "{exits:?}");
    Ok(())
}

#[test]
fn a_movement_numbers_lanes_across_separate_roads() -> TestResult {
    let long = |key: &str, from: &str, to: &str| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm: 4_000_000,
        lanes: Lane::numbered(2),
    };
    let net = RoadNetwork::new(
        ["a", "b", "c", "d"]
            .map(|name| Node::named(MAP, name))
            .into(),
        vec![long("first", "a", "b"), long("second", "c", "d")],
    )?;
    let passing = Passing::Everyone;
    let mut run = SimulationRun::new(&net, RunRules { passing, ..rules() }, 42)?;
    run.submit((0..12).map(|i| trip(&format!("{i:02}"), "c", "d", i % 4 == 0, i * 24)))?;
    let watched = trip("01", "c", "d", false, 24).id;
    run.watch(watched.clone());
    let lanes: Vec<_> = run.lanes().map(|lane| lane.link.label()).collect();
    let (mut passes, mut told) = (0, 0);
    while !run.finished() {
        assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
        let possible = run.opportunities();
        let turn = run.step(2)?.clone();
        for pass in turn.passes {
            assert_eq!([&lanes[pass.home], &lanes[pass.away]], ["second"; 2]);
            if pass.start == u64::from(turn.step) {
                assert!(possible.contains(&pass));
                passes += 1;
            }
        }
        for change in turn.lane_changes {
            assert_eq!([&lanes[change.from], &lanes[change.to]], ["second"; 2]);
        }
        for decision in turn.decisions {
            let place = decision.after.or(decision.before).ok_or("No place")?;
            assert_eq!(lanes[place.1], "second");
            told += 1;
        }
    }
    assert!(passes > 0 && told > 0);
    assert!(run.has_entered(&watched));
    Ok(())
}

/// People read a turn, so its vehicles follow the names of the roads, then the
/// lane, front to back, whatever order the IDs have.
#[test]
fn a_turn_lists_vehicles_by_road_name() -> TestResult {
    let net = highway()?;
    let links = net.links().iter();
    let from: BTreeMap<_, _> = links.map(|l| (l.label(), l.from)).collect();
    let nodes = net.nodes().iter();
    let names: BTreeMap<_, _> = nodes.map(|n| (n.id, n.label())).collect();
    let mut run = SimulationRun::new(&net, controlled(), 42)?;
    run.submit(busy())?;
    let mut most = 0;
    while !run.finished() {
        let turn = run.advance(1)?;
        let vehicles = turn["vehicles"].as_array().ok_or("Missing vehicles")?;
        let order = |row: &Value| {
            let link = row["link"].as_str()?.to_owned();
            let front = std::cmp::Reverse(row["front_mm"].as_i64()?);
            Some((
                names[&from[&link]].clone(),
                link,
                row["lane"].as_u64()?,
                front,
            ))
        };
        let order: Option<Vec<_>> = vehicles.iter().map(order).collect();
        let order = order.ok_or("Incomplete vehicle")?;
        assert!(order.is_sorted());
        most = most.max(order.len());
    }
    assert!(most > 10);
    Ok(())
}

/// Names are labels. Without them, or with others, the same vehicles are in
/// the same places at every movement.
#[test]
fn names_never_change_traffic() -> TestResult {
    let net = highway()?;
    let relabel = |f: &dyn Fn(usize) -> Option<String>| {
        let mut nodes = net.nodes().to_vec();
        let mut links = net.links().to_vec();
        for (i, node) in nodes.iter_mut().enumerate() {
            node.name = f(i);
        }
        for (i, link) in links.iter_mut().enumerate() {
            link.name = f(i);
        }
        RoadNetwork::connected(nodes, links, net.connections().to_vec())
    };
    let play = |roads: &RoadNetwork| -> TestResult<Vec<Movement>> {
        let mut run = SimulationRun::new(roads, controlled(), 42)?;
        run.submit(busy().into_iter().map(|mut proposal| {
            for end in [&mut proposal.trip.origin, &mut proposal.trip.destination] {
                *end = NodeId::named(MAP, &end.to_string()).into();
            }
            proposal
        }))?;
        let mut out = vec![];
        while !run.finished() {
            assert!(run.next_step() < Some(LIMIT), "Traffic never cleared");
            out.push(run.step(1)?.clone());
        }
        Ok(out)
    };
    let expected = play(&net)?;
    let renamed = relabel(&|i| Some(format!("n{}", 99 - i)))?;
    let unnamed = relabel(&|_| None)?;
    assert!(expected == play(&renamed)?);
    assert!(expected == play(&unnamed)?);
    let mut run = SimulationRun::new(&unnamed, rules(), 42)?;
    let mut first = trip("a", "north", "south", false, 0);
    first.trip.origin = NodeId::named(MAP, "north").into();
    first.trip.destination = NodeId::named(MAP, "south").into();
    run.submit([first])?;
    // Without a name, people read the ID.
    let turn = run.advance(1)?;
    let approach = LinkId::named(MAP, "a.approach").to_string();
    assert_eq!(turn["vehicles"][0]["link"], approach);
    Ok(())
}
