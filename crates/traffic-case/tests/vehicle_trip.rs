//! An independent Rust consumer of the shared v1 approval vectors.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Lane, Link, Node, RoadNetwork, RunRules, SimulationRun, TripProposal,
    admission::{AdmissionBatch, Scenario, Status},
};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use traffic_case::input::parse;
use traffic_case::workday;

const CASE: &[u8] = include_bytes!("../../../prototypes/milestones/fixtures/vehicle-trip/v1.json");
const OPEN_RUN: &[u8] =
    include_bytes!("../../../prototypes/milestones/fixtures/vehicle-trip/open-run-v1.json");
const BRIDGE: &[u8] =
    include_bytes!("../../../prototypes/milestones/fixtures/vehicle-trip/bridge-v1.json");

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;

fn inputs(case: &Value) -> TestResult<(Scenario, Vec<TripProposal>)> {
    let scenario = Scenario {
        world: serde_json::from_value(case["world"].clone())?,
        seed: serde_json::from_value(case["seed"].clone())?,
        steps_per_second: serde_json::from_value(case["steps_per_second"].clone())?,
        sources: serde_json::from_value(case["sources"].clone())?,
        origins: serde_json::from_value(case["origins"].clone())?,
        destinations: serde_json::from_value(case["destinations"].clone())?,
        vehicle_types: serde_json::from_value(case["vehicle_types"].clone())?,
        vehicles: serde_json::from_value(case["vehicles"].clone())?,
        travelers: serde_json::from_value(case["travelers"].clone())?,
    };
    Ok((scenario, proposals(case)?))
}

fn proposals(value: &Value) -> TestResult<Vec<TripProposal>> {
    Ok(value["commands"]
        .as_array()
        .ok_or("Missing commands")?
        .iter()
        .map(TripProposal::from_value)
        .collect::<Result<_, _>>()?)
}

#[test]
fn every_outcome_matches_the_portable_vectors_in_either_order() -> TestResult {
    let case = parse(CASE)?;
    let (scenario, mut requests) = inputs(&case)?;
    let original = AdmissionBatch::new(scenario.clone(), requests.clone())?;
    for _ in 0..2 {
        let mut batch = AdmissionBatch::new(scenario.clone(), requests.clone())?;
        assert_eq!(batch, original);
        assert_eq!(batch.outcomes().count(), 0);
        for step in case["steps"].as_array().ok_or("Missing steps")? {
            let at = batch.next_step().ok_or("No movement")?;
            assert_eq!(at, step["at"]);
            let blocked = serde_json::from_value(step["blocked"].clone())?;
            batch.advance(&blocked)?;
            let actual = batch.outcomes().map(|r| r.to_value()).collect::<Vec<_>>();
            assert_eq!(
                Value::Array(actual),
                step["expected"],
                "first different step {at}"
            );
        }
        requests.reverse();
    }
    Ok(())
}

/// The run decides for itself when an entry is occupied and when a vehicle
/// arrives. These road lengths make it agree with the vectors' `blocked` and
/// `arrivals`: Oak stays occupied until movement 5, and the clinic car that
/// enters Elm at movement 1 clears its 12 m during movement 9.
#[test]
fn an_open_run_matches_the_portable_vectors_however_calls_are_divided() -> TestResult {
    let case = parse(OPEN_RUN)?;
    let node = |key: &str| Node { key: key.into() };
    let road = |key: &str, from: &str, to: &str, length_mm| Link {
        key: key.into(),
        from: from.into(),
        to: to.into(),
        length_mm,
        lanes: Lane::numbered(1),
    };
    let network = RoadNetwork::new(
        [
            "oak.entry",
            "campus.exit",
            "elm.entry",
            "hospital.exit",
            "hospital.entry",
            "elm.exit",
        ]
        .map(node)
        .into(),
        vec![
            road("oak", "oak.entry", "campus.exit", 30_000),
            road("elm", "elm.entry", "hospital.exit", 12_000),
            road("elm.back", "hospital.entry", "elm.exit", 12_000),
        ],
    )?;
    // As written, then one trip per accepted call from the last to the first.
    for reversed_singles in [false, true] {
        let rules = RunRules {
            world: serde_json::from_value(case["world"].clone())?,
            sources: serde_json::from_value(case["sources"].clone())?,
            vehicle_types: serde_json::from_value(case["vehicle_types"].clone())?,
            vehicles: serde_json::from_value(case["vehicles"].clone())?,
            travelers: serde_json::from_value(case["travelers"].clone())?,
            ..Default::default()
        };
        let seed = case["seed"].as_i64().ok_or("Missing seed")?;
        let mut run = SimulationRun::new(&network, rules, seed)?;
        for step in case["steps"].as_array().ok_or("Missing steps")? {
            let mut calls = vec![];
            for call in step["calls"].as_array().ok_or("Missing calls")? {
                let refused = call["refused"].as_bool().ok_or("Missing refused")?;
                let trips = proposals(call)?;
                if reversed_singles && !refused {
                    calls.extend(trips.into_iter().map(|trip| (vec![trip], refused)));
                } else {
                    calls.push((trips, refused));
                }
            }
            if reversed_singles {
                calls.reverse();
            }
            for (trips, refused) in calls {
                assert_eq!(run.submit(trips.clone()).is_err(), refused, "{trips:?}");
            }
            let turn = run.advance(1)?;
            assert_eq!(turn["step"], step["at"]);
            assert_eq!(turn["outcomes"], step["expected"]);
            assert_eq!(turn["arrivals"], step["arrivals"]);
        }
    }
    Ok(())
}

#[test]
fn grants_follow_demand_order_instead_of_origin_order() -> TestResult {
    let (mut scenario, commands) = inputs(&parse(CASE)?)?;
    let mut first = commands[0].clone();
    first.id.key = "a".into();
    let mut second = first.clone();
    second.id.key = "b".into();
    second.trip.origin = "elm.entry".into();
    scenario.origins.insert(second.trip.origin.clone());
    let expected = vec![first.id.clone(), second.id.clone()];
    let mut batch = AdmissionBatch::new(scenario, [second, first])?;
    assert_eq!(batch.advance(&BTreeSet::new())?, expected);
    Ok(())
}

#[test]
fn invalid_step_never_consumes_a_retry_or_reserves_an_identity() -> TestResult {
    let (scenario, commands) = inputs(&parse(CASE)?)?;
    let mut batch = AdmissionBatch::new(scenario, commands)?;
    let before = batch.clone();
    assert!(
        batch
            .advance(&BTreeSet::from(["not_in_scenario".into()]))
            .is_err()
    );
    assert_eq!(batch, before);
    assert!(parse(br#"{"key":"a","key":"a"}"#).is_err());
    Ok(())
}

#[test]
fn conflict_does_not_claim_the_uncontested_person() -> TestResult {
    let (scenario, commands) = inputs(&parse(CASE)?)?;
    let people = scenario.travelers.iter().cloned().collect::<Vec<_>>();
    let mut proposal = commands[0].clone();
    let mut batch_commands = Vec::new();
    for (key, refs) in [
        ("1", vec![people[0].clone()]),
        ("2", people.clone()),
        ("3", vec![people[1].clone()]),
    ] {
        proposal.id.key = key.into();
        proposal.trip.traveler_ids = refs;
        batch_commands.push(proposal.clone());
    }
    let mut batch = AdmissionBatch::new(scenario, batch_commands)?;
    batch.advance(&BTreeSet::new())?;
    assert_eq!(
        batch.outcomes().map(|row| row.status).collect::<Vec<_>>(),
        [
            Status::Admitted(0),
            Status::Rejected("identity_conflict"),
            Status::Waiting
        ]
    );
    Ok(())
}

#[test]
fn bridge_identity_keeps_its_legacy_key() -> TestResult {
    let case = parse(BRIDGE)?;
    let trip = TripProposal::from_value(&case["proposal"])?;
    let mut planned = trip.clone();
    planned.trip.vehicle_id = None;
    planned.trip.traveler_ids.clear();
    for workers in [1, 2] {
        let mut observed = None;
        workday::proposals(42, workers, |proposal| {
            observed = Some(proposal);
            Err("sample obtained".into())
        })
        .expect_err("sample stops at first proposal");
        assert_eq!(observed.as_ref(), Some(&planned));
        workday::committed_trips(42, workers, |proposal| {
            observed = Some(proposal);
            Err("sample obtained".into())
        })
        .expect_err("sample stops at first committed trip");
        assert_eq!(observed.as_ref(), Some(&trip));
    }
    let mut first = None;
    workday::run(42, 1, |event| {
        first = Some(event.record());
        Err("sample obtained".into())
    })
    .expect_err("sample stops at first record");
    let legacy = first.ok_or("Missing first record")?;
    assert_eq!(legacy, case["legacy"]);
    assert_eq!(
        trip.trip.vehicle_id.as_deref(),
        legacy["vehicle"]["id"].as_str()
    );
    assert_eq!(
        json!(trip.trip.traveler_ids),
        json!([legacy["driver"]["id"]])
    );
    assert_eq!(trip.trip.origin, case["route"][0]);
    assert_eq!(trip.trip.destination, case["route"][2]);
    Ok(())
}
