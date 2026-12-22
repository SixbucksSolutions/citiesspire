//! Compare a hand-written departure list with two generated profiles.
//! Pass a fresh file path for the first mismatch. A match writes no file.
#![forbid(unsafe_code)]

use citiesspire_traffic_demand::Profile;
use citiesspire_traffic_sim::{
    Lane, Link, LinkId, Node, NodeId, RoadNetwork, RunRules, SimulationRun,
};
use citiesspire_traffic_trip::{TripKey, TripProposal, VehicleTrip};
use serde_json::{Value, json};
use std::fs::File;
use std::io::Write;
use std::path::Path;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = "town";
const SEED: i64 = 42;

pub fn departures() -> Vec<TripProposal> {
    [
        ("school", "0.0", "oak.entry", "campus.exit", 0),
        ("school", "0.1", "oak.entry", "campus.exit", 0),
        ("school", "2.0", "oak.entry", "campus.exit", 2),
        ("clinic", "0.0", "elm.entry", "clinic.exit", 0),
    ]
    .into_iter()
    .map(
        |(source, key, origin, destination, desired_departure_time)| TripProposal {
            id: TripKey {
                source: source.into(),
                key: key.into(),
            },
            trip: VehicleTrip {
                origin: origin.into(),
                destination: destination.into(),
                vehicle_type: "car".into(),
                desired_departure_time,
                vehicle_id: None,
                traveler_ids: Vec::new(),
            },
        },
    )
    .collect()
}

pub fn generated() -> Result<Vec<TripProposal>> {
    let school = Profile {
        source: "school",
        origin: "oak.entry",
        destination: "campus.exit",
        vehicle_type: "car",
        steps_per_interval: 1,
        counts: &[2, 0, 1],
    };
    let clinic = Profile {
        source: "clinic",
        origin: "elm.entry",
        destination: "clinic.exit",
        counts: &[1],
        ..school
    };
    Ok(school
        .generate(SEED)?
        .chain(clinic.generate(SEED)?)
        .collect())
}

fn town() -> Result<RoadNetwork> {
    let roads = [
        ("oak", "oak.entry", "campus.exit"),
        ("elm", "elm.entry", "clinic.exit"),
    ];
    let node = |name: &str| Node::named(MAP, name);
    Ok(RoadNetwork::new(
        roads
            .iter()
            .flat_map(|&(_, from, to)| [node(from), node(to)])
            .collect(),
        roads
            .map(|(key, from, to)| Link {
                id: LinkId::named(MAP, key),
                name: Some(key.into()),
                from: NodeId::named(MAP, from),
                to: NodeId::named(MAP, to),
                length_mm: 30_000,
                lanes: Lane::numbered(1),
            })
            .into(),
    )?)
}

fn rules() -> RunRules {
    RunRules {
        world: "town".into(),
        sources: ["school".into(), "clinic".into()].into(),
        vehicle_types: ["car".into()].into(),
        vehicles: Default::default(),
        travelers: Default::default(),
        ..Default::default()
    }
}

/// Restore after the first contested departure and again during travel.
/// Switch the worker count at each restore to exercise both directions.
pub fn record(
    proposals: Vec<TripProposal>,
    mut workers: usize,
    restore: bool,
) -> Result<Vec<Value>> {
    let network = town()?;
    let mut run = SimulationRun::new(&network, rules(), SEED)?;
    run.submit(proposals)?;
    let mut steps = Vec::new();
    while !run.finished() {
        steps.push(run.advance(workers)?);
        if restore && matches!(steps.len(), 1 | 3) {
            run = SimulationRun::restore(&network, run.checkpoint())?;
            workers = 3 - workers;
        }
    }
    Ok(steps)
}

/// Compare compact UTF-8 JSON, including the line terminator. An absent
/// step on either side is retained as null, never treated as a match.
pub fn compare(expected: &[Value], actual: &[Value], variant: &str, evidence: &Path) -> Result<()> {
    for step in 0..expected.len().max(actual.len()) {
        let a = expected.get(step);
        let b = actual.get(step);
        let line = |value: &Value| format!("{value}\n");
        if a.map(line) != b.map(line) {
            let difference = json!({"variant": variant, "step": step, "expected": a, "actual": b});
            let mut file = File::create_new(evidence)?;
            writeln!(file, "{difference}")?;
            return Err(format!(
                "First difference at step {step} for {variant}. See {}",
                evidence.display()
            )
            .into());
        }
    }
    Ok(())
}

pub fn verify(evidence: &Path) -> Result<Value> {
    if evidence.try_exists()? {
        return Err("Choose an unused file path for mismatch evidence".into());
    }
    let planned = departures();
    let expected = record(planned.clone(), 1, false)?;
    let mut comparisons = 0;
    for (producer, trips) in [("list", planned.clone()), ("profile", generated()?)] {
        for workers in [1, 2] {
            for restore in [false, true] {
                let mut proposals = trips.clone();
                if restore {
                    proposals.reverse();
                    proposals.extend_from_within(..);
                }
                let actual = record(proposals, workers, restore)?;
                let variant = format!(
                    "{producer}, initial workers {workers}, restore/reverse/retry {restore}"
                );
                compare(&expected, &actual, &variant, evidence)?;
                comparisons += 1;
            }
        }
    }
    let last = expected.last().ok_or("No committed movements")?;
    let mut departures = Vec::new();
    for p in planned {
        let outcome = last["outcomes"]
            .as_array()
            .ok_or("Missing outcomes")?
            .iter()
            .find(|o| o["source"] == p.id.source && o["key"] == p.id.key)
            .ok_or("Missing trip")?;
        if outcome["status"] != "admitted" {
            return Err(format!("Expected admission for {:?}", p.id).into());
        }
        departures.push(json!({"source": p.id.source, "key": p.id.key,
            "desired_departure_time": p.trip.desired_departure_time,
            "actual_departure_time": outcome["actual_departure_time"],
            "departure_delay": outcome["departure_delay"]}));
    }
    Ok(
        json!({"comparisons": comparisons, "matched_steps_per_run": expected.len(),
        "steps_per_second": 12, "departures": departures}),
    )
}

#[cfg(not(test))]
fn main() -> Result<()> {
    let args = std::env::args_os().skip(1).collect::<Vec<_>>();
    let [file] = args.as_slice() else {
        return Err("Usage: compare_trips <unused-mismatch-file>".into());
    };
    println!(
        "{}",
        serde_json::to_string_pretty(&verify(Path::new(file))?)?
    );
    Ok(())
}
