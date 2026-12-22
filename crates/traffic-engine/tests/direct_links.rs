//! Traffic-engine tests with hand-authored demand and no generator.
#![forbid(unsafe_code)]
use serde_json::json;
use traffic_engine::{
    TripKey, TripProposal, VehicleTrip,
    admission::{Scenario, Status},
    motion::safe_speed,
    road::{Link, RoadRun},
};

type TestResult<T = ()> = Result<T, Box<dyn std::error::Error>>;

fn town() -> Scenario {
    Scenario {
        world: "sample".into(),
        seed: 42,
        steps_per_second: 12,
        sources: ["residents".into()].into(),
        origins: ["home".into()].into(),
        destinations: ["school".into(), "factory".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        vehicles: Default::default(),
        travelers: Default::default(),
    }
}

fn road() -> Link {
    Link {
        origin: "home".into(),
        destination: "school".into(),
        length_mm: 30_000,
    }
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
    let mut run = RoadRun::new(town(), vec![road()], vec![a, b.clone(), b])?;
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
    let mut run = RoadRun::new(town(), vec![road()], vec![plan])?;
    let frame = run.advance(1)?;
    assert_eq!(frame["creations"], json!([]));
    assert_eq!(frame["outcomes"][0]["reason"], "invalid_destination");
    assert!(run.finished());
    Ok(())
}

#[test]
fn new_run_isolated_from_a_failed_step_and_existing_ids_are_never_recreated() -> TestResult {
    let mut s = town();
    let id = "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e";
    s.vehicles.insert(id.into(), "car".into());
    let mut a = trip("a", "car", 0);
    a.trip.vehicle_id = Some(id.into());
    let mut run = RoadRun::new(s, vec![road()], vec![a])?;
    let mut restored = RoadRun::restore(run.checkpoint());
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
fn validate_physical_inputs_and_avoid_negative_wrap() {
    assert_eq!(safe_speed(-1), 0);
    assert_eq!(safe_speed(i32::MIN), 0);
    assert_eq!(safe_speed(0), 0);
    assert!(RoadRun::new(town(), vec![road(), road()], vec![]).is_err());
    for n in [-1, 11999, i32::MAX] {
        assert!(
            RoadRun::new(
                town(),
                vec![Link {
                    length_mm: n,
                    ..road()
                }],
                vec![]
            )
            .is_err()
        );
    }
    assert!(
        RoadRun::new(
            Scenario {
                steps_per_second: 1,
                ..town()
            },
            vec![road()],
            vec![]
        )
        .is_err()
    );
}
