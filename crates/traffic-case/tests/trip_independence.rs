//! VehicleTrip v1 parity across producers, delivery order, workers and restore.
#![forbid(unsafe_code)]

#[path = "../examples/compare_trips.rs"]
mod example;

use serde_json::Value;
use std::collections::BTreeSet;
use std::fs;
use std::path::PathBuf;
use uuid::Uuid;

type TestResult = Result<(), Box<dyn std::error::Error>>;

fn evidence() -> PathBuf {
    std::env::temp_dir().join(format!("trip-difference-{}.json", Uuid::now_v7()))
}

#[test]
fn both_producers_replay_the_complete_journeys() -> TestResult {
    assert_eq!(example::departures(), example::generated()?);
    let path = evidence();
    let summary = example::verify(&path)?;
    assert!(!path.exists());
    assert_eq!(summary["comparisons"], 8);
    let departures = summary["departures"].as_array().ok_or("No departures")?;
    assert_eq!(departures.len(), 4);
    for (row, (desired, actual)) in departures.iter().zip([(0, 0), (0, 5), (2, 23), (0, 0)]) {
        assert_eq!(row["desired_departure_time"], desired);
        assert_eq!(row["actual_departure_time"], actual);
        assert_eq!(row["departure_delay"], actual - desired);
    }
    let steps = example::record(example::departures(), 1, false)?;
    assert_eq!(summary["matched_steps_per_run"], steps.len());

    // The restore points must exercise live traffic and a queued vehicle.
    for index in [0, 2] {
        let step = &steps[index];
        let vehicles = step["vehicles"].as_array().ok_or("No active vehicles")?;
        assert_eq!(vehicles.len(), 2);
        assert_ne!(vehicles[0]["origin"], vehicles[1]["origin"]);
        assert!(
            step["outcomes"]
                .as_array()
                .ok_or("No outcomes")?
                .iter()
                .any(|o| o["source"] == "school" && o["key"] == "0.1" && o["status"] == "waiting")
        );
    }
    let mut arrivals = Vec::new();
    for step in &steps {
        arrivals.extend(step["arrivals"].as_array().ok_or("No arrivals array")?);
    }
    let last = steps.last().ok_or("No movements")?;
    let outcomes = last["outcomes"].as_array().ok_or("No final outcomes")?;
    let ids = outcomes
        .iter()
        .filter_map(|o| o["vehicle_id"].as_str())
        .collect::<BTreeSet<_>>();
    assert_eq!(ids.len(), 4);
    assert_eq!(outcomes.len(), 4);
    assert_eq!(arrivals.len(), 4);
    assert_eq!(
        ids,
        arrivals.into_iter().filter_map(Value::as_str).collect()
    );
    assert!(last["vehicles"].as_array().is_some_and(Vec::is_empty));
    Ok(())
}

#[test]
fn a_changed_departure_keeps_the_first_different_pair() -> TestResult {
    let mut changed = example::generated()?;
    changed[2].trip.desired_departure_time += 1;
    let expected = example::record(example::departures(), 1, false)?;
    let actual = example::record(changed, 2, true)?;
    let path = evidence();
    assert!(example::compare(&expected, &actual, "late", &path).is_err());
    let saved = fs::read(&path)?;
    let difference: Value = serde_json::from_slice(&saved)?;
    assert_eq!(difference["step"], 2);
    assert_eq!(difference["expected"], expected[2]);
    assert_eq!(difference["actual"], actual[2]);
    assert_ne!(expected[2], actual[2]);
    assert!(example::compare(&expected, &actual[..1], "short", &path).is_err());
    assert_eq!(saved, fs::read(&path)?);
    fs::remove_file(path)?;
    Ok(())
}

#[test]
fn a_missing_last_movement_is_a_mismatch() -> TestResult {
    let expected = example::record(example::departures(), 1, false)?;
    let (last, prefix) = expected.split_last().ok_or("No movements")?;
    let path = evidence();
    assert!(example::compare(&expected, prefix, "short", &path).is_err());
    let difference: Value = serde_json::from_slice(&fs::read(&path)?)?;
    assert_eq!(difference["step"], prefix.len());
    assert_eq!(&difference["expected"], last);
    assert_eq!(difference.get("actual"), Some(&Value::Null));
    fs::remove_file(path)?;
    Ok(())
}
