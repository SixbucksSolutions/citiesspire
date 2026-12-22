//! Headless consumer. Try the built-in list, or pass a VehicleTrip v1 JSONL path.
//! This example depends on the engine and contract only, never on a generator.
#![forbid(unsafe_code)]
use serde_json::json;
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use traffic_engine::{
    TripKey, TripProposal, VehicleTrip,
    admission::Scenario,
    road::{Link, RoadRun},
};
use traffic_trip::input;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn plans() -> Result<Vec<TripProposal>> {
    let mut args = std::env::args_os().skip(1);
    let Some(file) = args.next() else {
        let trip = VehicleTrip {
            origin: "oak.entry".into(),
            destination: "campus.exit".into(),
            vehicle_type: "car".into(),
            desired_departure_time: 0,
            vehicle_id: None,
            traveler_ids: Vec::new(),
        };
        let plan = |key: &str, trip: VehicleTrip| TripProposal {
            id: TripKey {
                source: "school".into(),
                key: key.into(),
            },
            trip,
        };
        return Ok(vec![
            plan("a", trip.clone()),
            plan("b", trip.clone()),
            plan(
                "c",
                VehicleTrip {
                    origin: "unknown".into(),
                    ..trip
                },
            ),
        ]);
    };
    if args.next().is_some() {
        return Err("Usage: run_trips [TRIPS.jsonl]".into());
    }
    let mut reader = BufReader::new(File::open(file)?);
    let mut input = Vec::new();
    let mut row = Vec::new();
    loop {
        row.clear();
        if reader
            .by_ref()
            .take(input::LIMIT as u64 + 1)
            .read_until(b'\n', &mut row)?
            == 0
        {
            break;
        }
        if input.len() >= 256 || !row.ends_with(b"\n") {
            return Err("Expected up to 256 LF-terminated proposals".into());
        }
        input.push(TripProposal::from_value(&input::parse(&row)?)?);
    }
    Ok(input)
}

fn main() -> Result<()> {
    let scenario = Scenario {
        world: "town".into(),
        seed: 42,
        steps_per_second: 12,
        sources: ["school".into()].into(),
        origins: ["oak.entry".into()].into(),
        destinations: ["campus.exit".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        vehicles: Default::default(),
        travelers: Default::default(),
    };
    let road = Link {
        origin: "oak.entry".into(),
        destination: "campus.exit".into(),
        length_mm: 30_000,
    };
    let mut run = RoadRun::new(scenario, vec![road], plans()?)?;
    let mut arrivals = 0;
    for _ in 0..3600 {
        let frame = run.advance(1)?;
        arrivals += frame["arrivals"]
            .as_array()
            .ok_or("Missing arrivals")?
            .len();
        if run.finished() {
            let observations = run
                .outcomes()
                .map(|o| {
                    let desired = run.trip(&o.id).map(|trip| trip.desired_departure_time);
                    json!({"desired_departure_time": desired, "outcome": o.to_value()})
                })
                .collect::<Vec<_>>();
            println!(
                "{}",
                json!({"steps_per_second":12,"arrivals":arrivals,"observations":observations})
            );
            return Ok(());
        }
    }
    Err("Town example unfinished after 3,600 movements".into())
}
