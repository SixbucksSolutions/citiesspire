//! Trips submitted while the clock runs, and vehicles that travel again.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Lane, Link, LinkId, Node, NodeId, RoadNetwork, RunRules, SimulationRun, Submission, TravelerId,
    TripKey, TripProposal, VehicleId, VehicleTrip, admission::Status,
};
use serde_json::{Value, json};

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;

/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = "town";

const SEED: i64 = 42;
const CAR: &str = "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e";
const SPARE: &str = "vehicle_20231002-c045-4884-9712-81933fe47943";
const ANA: &str = "citizen_a4655e1a-5215-4393-bbb8-d7d336f72478";
const BEN: &str = "citizen_b60dbac4-d4c8-4a60-9bd4-91881614bb55";
/// A car enters at movement 0 and its rear clears 30 m during movement 20.
const LAST_MOVEMENT: u32 = 20;

#[expect(clippy::expect_used, reason = "the tests name only valid IDs")]
fn car(id: &str) -> VehicleId {
    id.parse().expect("valid vehicle")
}

#[expect(clippy::expect_used, reason = "the tests name only valid IDs")]
fn person(id: &str) -> TravelerId {
    id.parse().expect("valid traveler")
}

/// One two-way street between home and work.
fn street() -> Result<RoadNetwork, String> {
    let link = |key: &str, from: &str, to: &str| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm: 30_000,
        lanes: Lane::numbered(1),
    };
    RoadNetwork::new(
        ["home", "work"].map(|name| Node::named(MAP, name)).into(),
        vec![link("out", "home", "work"), link("back", "work", "home")],
    )
}

fn start(network: &RoadNetwork) -> Result<SimulationRun<'_>, String> {
    let rules = RunRules {
        world: "sample".into(),
        sources: ["residents".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        vehicles: [CAR, SPARE].map(|id| (car(id), "car".into())).into(),
        travelers: [ANA, BEN].map(person).into(),
        ..Default::default()
    };
    SimulationRun::new(network, rules, SEED)
}

/// A trip to work in a new car with nobody named aboard.
fn trip(key: &str, at: u32) -> TripProposal {
    TripProposal {
        id: TripKey {
            source: "residents".into(),
            key: key.into(),
        },
        trip: VehicleTrip {
            origin: NodeId::named(MAP, "home").into(),
            destination: NodeId::named(MAP, "work").into(),
            desired_departure_time: at,
            vehicle_type: "car".into(),
            vehicle_id: None,
            traveler_ids: vec![],
        },
    }
}

fn with(mut proposal: TripProposal, vehicle: Option<&str>, people: &[&str]) -> TripProposal {
    proposal.trip.vehicle_id = vehicle.map(car);
    proposal.trip.traveler_ids = people.iter().copied().map(person).collect();
    proposal
}

fn homeward(mut proposal: TripProposal) -> TripProposal {
    proposal.trip.origin = NodeId::named(MAP, "work").into();
    proposal.trip.destination = NodeId::named(MAP, "home").into();
    proposal
}

fn truck(mut proposal: TripProposal) -> TripProposal {
    proposal.trip.vehicle_type = "truck".into();
    proposal
}

fn advance_to(run: &mut SimulationRun<'_>, step: u32) -> TestResult {
    while run.next_step() != Some(step) {
        run.advance(1)?;
    }
    Ok(())
}

fn statuses(run: &SimulationRun<'_>) -> Vec<(String, Status)> {
    run.outcomes().map(|o| (o.id.key, o.status)).collect()
}

fn status(run: &SimulationRun<'_>, key: &str) -> Option<Status> {
    run.outcomes().find(|o| o.id.key == key).map(|o| o.status)
}

/// Everything a client can observe matches, now and until both roads clear.
fn assert_same_future(a: &mut SimulationRun<'_>, b: &mut SimulationRun<'_>) -> TestResult {
    assert_eq!(a.submissions(), b.submissions());
    assert_eq!(statuses(a), statuses(b));
    for _ in 0..200 {
        assert_eq!(a.finished(), b.finished());
        assert_eq!(a.advance(1)?.to_string(), b.advance(1)?.to_string());
    }
    assert!(a.finished());
    Ok(())
}

#[test]
fn trips_submitted_before_the_same_movement_are_one_group() -> TestResult {
    let net = street()?;
    let trips = [
        trip("d", 4),
        trip("c", 3),
        truck(trip("x", 3)),
        trip("b", 3),
        trip("c", 3),
        trip("x", 3),
    ];
    let begin = || -> TestResult<SimulationRun<'_>> {
        let mut run = start(&net)?;
        run.submit([homeward(trip("a", 0))])?;
        advance_to(&mut run, 3)?;
        Ok(run)
    };
    let mut whole = begin()?;
    whole.submit(trips.clone())?;
    let mut turns = vec![];
    while !whole.finished() {
        turns.push(whole.advance(1)?.to_string());
    }
    assert_eq!(
        statuses(&whole),
        [
            ("a".into(), Status::Admitted(0)),
            ("b".into(), Status::Admitted(3)),
            ("c".into(), Status::Admitted(8)),
            ("d".into(), Status::Admitted(26)),
            ("x".into(), Status::Rejected("conflicting_key")),
        ]
    );
    // One call for each trip, in every rotation and both directions. A restore
    // between two calls keeps the group open.
    for turn in 0..trips.len() {
        for reverse in [false, true] {
            let mut order = trips.clone();
            order.rotate_left(turn);
            if reverse {
                order.reverse();
            }
            let mut parts = begin()?;
            for one in order {
                parts.submit([one])?;
                parts = SimulationRun::restore(&net, parts.checkpoint())?;
            }
            let mut actual = vec![];
            while !parts.finished() {
                actual.push(parts.advance(2)?.to_string());
            }
            assert_eq!(actual, turns);
        }
    }
    Ok(())
}

#[test]
fn an_exact_retry_changes_nothing_at_any_time() -> TestResult {
    let net = street()?;
    let mut unknown = trip("lost", 0);
    unknown.trip.origin = "nowhere".into();
    let batch = [
        trip("a", 2),
        trip("b", 2),
        unknown,
        trip("x", 2),
        truck(trip("x", 2)),
    ];
    let mut quiet = start(&net)?;
    let mut noisy = start(&net)?;
    quiet.submit(batch.clone())?;
    noisy.submit(batch.clone())?;
    // Scheduled at 1, waiting and on the road from 3, arrived at the end.
    for _ in 0..60 {
        assert_eq!(quiet.advance(1)?, noisy.advance(1)?);
        noisy.submit(batch.clone())?;
        assert_eq!(quiet.finished(), noisy.finished());
        assert_eq!(quiet.submissions(), noisy.submissions());
        assert_eq!(statuses(&quiet), statuses(&noisy));
    }
    assert!(noisy.finished());
    assert_eq!(status(&noisy, "a"), Some(Status::Admitted(2)));
    assert_eq!(status(&noisy, "b"), Some(Status::Admitted(7)));
    Ok(())
}

#[test]
fn every_refused_submission_leaves_the_run_unchanged() -> TestResult {
    let net = street()?;
    let begin = || -> TestResult<SimulationRun<'_>> {
        let mut run = start(&net)?;
        run.submit([trip("a", 0), trip("later", 30)])?;
        advance_to(&mut run, 5)?;
        run.submit([trip("pending", 6)])?;
        Ok(run)
    };
    for (bad, reason) in [
        (trip("", 9), "Invalid token for key"),
        (
            trip("late", 4),
            "Trip residents/late asks to depart at movement 4, before the next movement 5",
        ),
        (
            truck(trip("a", 0)),
            "Trip residents/a was already submitted with different details",
        ),
        // Even a version that could still take effect.
        (
            trip("later", 31),
            "Trip residents/later was already submitted with different details",
        ),
    ] {
        // Good news on both sides must not leak in, nor create a conflict.
        let call = [trip("new", 6), truck(trip("pending", 6)), bad, trip("z", 7)];
        for reverse in [false, true] {
            let mut call = call.clone();
            if reverse {
                call.reverse();
            }
            let mut run = begin()?;
            assert_eq!(run.submit(call), Err(reason.to_owned()));
            assert_eq!(status(&run, "a"), Some(Status::Admitted(0)));
            assert!(run.trip(&trip("new", 6).id).is_none());
            assert_same_future(&mut run, &mut begin()?)?;
            assert_eq!(status(&run, "pending"), Some(Status::Admitted(6)));
            assert_eq!(status(&run, "later"), Some(Status::Admitted(30)));
        }
    }
    Ok(())
}

#[test]
fn a_trip_can_depart_at_the_very_next_movement() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    advance_to(&mut run, 5)?;
    assert!(run.submit([trip("a", 4)]).is_err());
    // The refused key was never taken.
    run.submit([trip("a", 5)])?;
    let turn = run.advance(1)?;
    assert_eq!(turn["outcomes"][0]["actual_departure_time"], 5);
    assert_eq!(turn["outcomes"][0]["departure_delay"], 0);
    Ok(())
}

#[test]
fn the_clock_runs_on_an_empty_road_until_a_late_trip_arrives() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    assert!(!run.finished());
    for step in 0..100 {
        assert_eq!(
            run.advance(1)?,
            json!({"schema":"citiesspire.road-step.v1","step":step,"seed":SEED,
                "creations":[],"outcomes":[],"vehicles":[],"arrivals":[]})
        );
        assert!(run.finished());
    }
    run.submit([trip("a", 102)])?;
    assert!(!run.finished());
    advance_to(&mut run, 102)?;
    assert_eq!(status(&run, "a"), Some(Status::Scheduled));
    let turn = run.advance(1)?;
    // Movement 102 is 8 whole seconds and 6 twelfths into the run.
    assert_eq!(turn["creations"][0]["created_tick"], 8);
    assert_eq!(turn["creations"][0]["created_substep"], 6);
    assert_eq!(turn["outcomes"][0]["departure_delay"], 0);
    advance_to(&mut run, 102 + LAST_MOVEMENT)?;
    assert!(!run.finished());
    let turn = run.advance(1)?;
    assert_eq!(turn["arrivals"], json!([turn["outcomes"][0]["vehicle_id"]]));
    assert!(run.finished());
    Ok(())
}

#[test]
fn a_late_rejection_is_reported_by_the_next_movement() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    advance_to(&mut run, 5)?;
    assert!(run.finished());
    let mut lost = trip("lost", 50);
    lost.trip.origin = "nowhere".into();
    run.submit([lost])?;
    // No committed movement has seen it, so no outcome may claim one did.
    assert_eq!(run.outcomes().count(), 0);
    assert!(!run.finished());
    let turn = run.advance(1)?;
    assert_eq!(turn["outcomes"][0]["reason"], "invalid_origin");
    assert_eq!(turn["outcomes"][0]["observed_at"], 5);
    assert!(run.finished());
    Ok(())
}

/// Submissions by movement. The rest of the story depends on each of them.
fn script() -> Vec<Submission> {
    let at = |at, trips| Submission { at, trips };
    vec![
        at(
            0,
            vec![with(trip("ana.out", 0), Some(CAR), &[ANA]), trip("b", 1)],
        ),
        at(3, vec![truck(trip("c", 3)), trip("d", 3)]),
        at(7, vec![trip("x", 9), truck(trip("x", 9))]),
        at(
            40,
            vec![homeward(with(trip("ana.back", 45), Some(CAR), &[ANA]))],
        ),
        at(41, vec![homeward(trip("e", 45))]),
    ]
}

/// Play the script for 120 movements, restoring before the given movements.
fn play(
    script: &[Submission],
    mut workers: usize,
    restores: &[u32],
) -> TestResult<(Vec<String>, Vec<Submission>)> {
    let net = street()?;
    let mut run = start(&net)?;
    let mut turns = vec![];
    for step in 0..120 {
        for group in script.iter().filter(|group| group.at == step) {
            run.submit(group.trips.clone())?;
        }
        if restores.contains(&step) {
            run = SimulationRun::restore(&net, run.checkpoint())?;
            workers = 3 - workers;
        }
        turns.push(run.advance(workers)?.to_string());
    }
    assert!(run.finished());
    Ok((turns, run.submissions()))
}

#[test]
fn the_record_of_submissions_replays_every_turn() -> TestResult {
    // The producer retries everything it has sent before each new group.
    let mut chatty = script();
    for i in 1..chatty.len() {
        let mut trips = chatty[i - 1].trips.clone();
        trips.extend(chatty[i].trips.clone());
        chatty[i].trips = trips;
    }
    let (turns, record) = play(&chatty, 1, &[])?;
    // The record keeps what changed the run and omits the retries.
    assert_eq!(record, script());
    // Every trip but the conflicting one entered, including the way back.
    let last: Value = serde_json::from_str(turns.last().ok_or("No turns")?)?;
    let departures: Vec<_> = last["outcomes"]
        .as_array()
        .ok_or("No outcomes")?
        .iter()
        .map(|o| (&o["key"], o["actual_departure_time"].as_u64()))
        .collect();
    assert_eq!(departures.len(), 7);
    for (key, actual) in departures {
        assert_eq!(actual.is_none(), key == "x", "{key}");
    }
    for workers in [1, 2] {
        // Before the first movement, with a queue, inside a conflicting
        // group, while idle and with a scheduled trip still to come.
        for restores in [&[][..], &[0, 4, 7, 38, 42]] {
            let (again, copy) = play(&record, workers, restores)?;
            assert_eq!(turns, again);
            assert_eq!(record, copy);
        }
    }
    // The comparison notices one trip missing, or taking effect a movement late.
    let mut late = record.clone();
    late[4].at += 1;
    assert_ne!(turns, play(&late, 1, &[])?.0);
    assert_ne!(turns, play(&record[..4], 1, &[])?.0);
    Ok(())
}

#[test]
fn a_checkpoint_carries_the_record_and_both_copies_continue_alone() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    run.submit([trip("a", 0)])?;
    advance_to(&mut run, 2)?;
    let checkpoint = run.checkpoint();
    run.submit([trip("b", 2)])?;
    let mut restored = SimulationRun::restore(&net, checkpoint)?;
    assert_eq!(restored.submissions().len(), 1);
    restored.submit([trip("c", 2)])?;
    // Another call before the same movement joins the same group.
    restored.submit([trip("d", 5)])?;
    assert_eq!(restored.submissions().len(), 2);
    let keys = |run: &SimulationRun<'_>| -> Vec<(u32, String)> {
        run.submissions()
            .iter()
            .flat_map(|s| s.trips.iter().map(|t| (s.at, t.id.key.clone())))
            .collect()
    };
    assert_eq!(keys(&run), [(0, "a".into()), (2, "b".into())]);
    assert_eq!(
        keys(&restored),
        [(0, "a".into()), (2, "c".into()), (2, "d".into())]
    );
    Ok(())
}

#[test]
fn an_arrival_frees_the_car_and_the_people_for_the_next_movement() -> TestResult {
    let net = street()?;
    let both = &[ANA, BEN];
    // The second trip needs the same car, or a person from it.
    for (vehicle, people) in [(Some(CAR), &[][..]), (Some(SPARE), &[BEN]), (None, &[ANA])] {
        for (due, expected) in [
            (LAST_MOVEMENT, Status::Rejected("identity_conflict")),
            (LAST_MOVEMENT + 1, Status::Admitted(LAST_MOVEMENT + 1)),
        ] {
            let second = homeward(with(trip("second", due), vehicle, people));
            // All planned at the start, or decided on the way.
            for submitted in [0, 10, due] {
                for workers in [1, 2] {
                    let mut run = start(&net)?;
                    run.submit([with(trip("first", 0), Some(CAR), both)])?;
                    for step in 0..=due {
                        if step == submitted {
                            run.submit([second.clone()])?;
                        }
                        let turn = run.advance(workers)?;
                        let arrived = turn["arrivals"] == json!([CAR]);
                        assert_eq!(arrived, step == LAST_MOVEMENT);
                    }
                    assert_eq!(status(&run, "second"), Some(expected.clone()));
                    // The finished trip still reads as it did.
                    let first = run.outcomes().next().ok_or("No outcome")?;
                    assert_eq!(first.status, Status::Admitted(0));
                    assert_eq!(first.vehicle_id, Some(car(CAR)));
                    assert_eq!(first.traveler_ids, both.map(person));
                }
            }
        }
    }
    Ok(())
}

#[test]
fn everyone_who_arrives_in_the_same_movement_is_free_for_the_next() -> TestResult {
    let net = street()?;
    let next = LAST_MOVEMENT + 1;
    for workers in [1, 2] {
        let mut run = start(&net)?;
        run.submit([
            with(trip("ana.out", 0), Some(CAR), &[ANA]),
            homeward(with(trip("ben.out", 0), Some(SPARE), &[BEN])),
            homeward(with(trip("ana.back", next), Some(CAR), &[ANA])),
            with(trip("ben.back", next), Some(SPARE), &[BEN]),
        ])?;
        for step in 0..=next {
            let turn = run.advance(workers)?;
            let arrivals = turn["arrivals"].as_array().map_or(0, Vec::len);
            assert_eq!(arrivals, if step == LAST_MOVEMENT { 2 } else { 0 });
        }
        for key in ["ana.back", "ben.back"] {
            assert_eq!(status(&run, key), Some(Status::Admitted(next)), "{key}");
        }
    }
    Ok(())
}

#[test]
fn an_arrival_frees_nobody_else() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    run.submit([
        with(trip("a", 0), Some(CAR), &[ANA]),
        homeward(with(trip("b", 10), Some(SPARE), &[BEN])),
        // Refused as a pair, which must not release or claim Ben.
        with(trip("c", 11), None, &[ANA, BEN]),
    ])?;
    advance_to(&mut run, LAST_MOVEMENT + 1)?;
    assert_eq!(
        status(&run, "c"),
        Some(Status::Rejected("identity_conflict"))
    );
    run.submit([
        with(trip("d", LAST_MOVEMENT + 1), Some(SPARE), &[]),
        with(trip("e", LAST_MOVEMENT + 1), None, &[BEN]),
        with(trip("f", LAST_MOVEMENT + 1), Some(CAR), &[ANA]),
    ])?;
    run.advance(1)?;
    for key in ["d", "e"] {
        assert_eq!(
            status(&run, key),
            Some(Status::Rejected("identity_conflict"))
        );
    }
    assert_eq!(status(&run, "f"), Some(Status::Admitted(LAST_MOVEMENT + 1)));
    Ok(())
}

#[test]
fn one_car_makes_many_trips_and_holds_its_claim_on_each() -> TestResult {
    let net = street()?;
    let mut run = start(&net)?;
    for leg in 0..4 {
        let at = leg * (LAST_MOVEMENT + 1);
        let mut next = with(trip(&format!("leg{leg}"), at), Some(CAR), &[ANA]);
        if leg % 2 == 1 {
            next = homeward(next);
        }
        run.submit([
            next,
            // Ana cannot be in two cars, on this leg or any other.
            homeward(with(trip(&format!("other{leg}"), at + 1), None, &[ANA])),
        ])?;
        advance_to(&mut run, at + LAST_MOVEMENT + 1)?;
        assert_eq!(
            status(&run, &format!("leg{leg}")),
            Some(Status::Admitted(at))
        );
        assert_eq!(
            status(&run, &format!("other{leg}")),
            Some(Status::Rejected("identity_conflict"))
        );
    }
    assert!(run.finished());
    Ok(())
}

#[test]
fn the_record_lists_every_version_of_a_conflict_in_one_order() -> TestResult {
    let network = street()?;
    let car = trip("a", 3);
    let mut versions = vec![car.clone(); 4];
    versions[1].trip.vehicle_type = "truck".into();
    // These two differ only in the order of the travelers.
    versions[2].trip.traveler_ids = vec![person(ANA), person(BEN)];
    versions[3].trip.traveler_ids = vec![person(BEN), person(ANA)];
    let mut records = vec![];
    for first in 0..versions.len() {
        let mut order = versions.clone();
        order.rotate_left(first);
        let retries = order.clone();
        for order in [order.clone(), order.into_iter().rev().collect()] {
            let mut run = start(&network)?;
            run.submit(order)?;
            run.submit(retries.clone())?;
            run.advance(1)?;
            run.submit(retries.clone())?;
            records.push(run.submissions());
        }
    }
    assert_eq!((records[0].len(), records[0][0].trips.len()), (1, 4));
    assert!(versions.iter().all(|v| records[0][0].trips.contains(v)));
    assert!(records.iter().all(|record| *record == records[0]));
    Ok(())
}
