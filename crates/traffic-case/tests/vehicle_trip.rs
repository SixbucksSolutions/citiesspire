//! An independent Rust consumer of the shared v1 approval vectors.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    TripProposal,
    admission::{AdmissionBatch, Scenario, Status},
};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use traffic_case::input::parse;
use traffic_case::workday;

const CASE: &[u8] = include_bytes!("../../../prototypes/milestones/fixtures/vehicle-trip/v1.json");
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
    let commands = case["commands"]
        .as_array()
        .ok_or("Missing commands")?
        .iter()
        .map(TripProposal::from_value)
        .collect::<Result<Vec<_>, _>>()?;
    Ok((scenario, commands))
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
