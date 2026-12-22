//! A citizen drives to work, then decides on a trip home while the clock runs.
//! The citizen's choices live here, in the client. The run is only handed trips.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Lane, Link, LinkId, Node, NodeId, RoadNetwork, RunRules, SimulationRun, Submission, TripKey,
    TripProposal, VehicleTrip,
};
use serde_json::Value;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = "town";

const SEED: i64 = 42;
const STEPS_PER_MINUTE: u32 = 12 * 60;
const CAR: &str = "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e";
const CITIZEN: &str = "citizen_a4655e1a-5215-4393-bbb8-d7d336f72478";

/// A two-way street of one kilometer, which is one link in each direction.
fn street() -> Result<RoadNetwork> {
    let link = |key: &str, from: &str, to: &str| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm: 1_000_000,
        lanes: Lane::numbered(1),
    };
    Ok(RoadNetwork::new(
        ["home", "work"].map(|name| Node::named(MAP, name)).into(),
        vec![
            link("street.out", "home", "work"),
            link("street.back", "work", "home"),
        ],
    )?)
}

fn start(network: &RoadNetwork) -> Result<SimulationRun<'_>> {
    let rules = RunRules {
        world: "town".into(),
        sources: ["citizen".into()].into(),
        vehicle_types: ["car".into()].into(),
        vehicles: [(CAR.parse()?, "car".into())].into(),
        travelers: [CITIZEN.parse()?].into(),
        ..Default::default()
    };
    Ok(SimulationRun::new(network, rules, SEED)?)
}

fn trip(key: &str, origin: &str, destination: &str, at: u32) -> Result<TripProposal> {
    Ok(TripProposal {
        id: TripKey {
            source: "citizen".into(),
            key: key.into(),
        },
        trip: VehicleTrip {
            origin: origin.into(),
            destination: destination.into(),
            vehicle_type: "car".into(),
            desired_departure_time: at,
            vehicle_id: Some(CAR.parse()?),
            traveler_ids: vec![CITIZEN.parse()?],
        },
    })
}

/// Time of day when movement `step` begins, for a run that starts at 08:00.
fn clock(step: u32) -> String {
    let seconds = 8 * 3600 + step / 12;
    let (hours, minutes) = (seconds / 3600, seconds / 60 % 60);
    format!("{hours:02}:{minutes:02}:{:02}", seconds % 60)
}

/// Describe a departure or an arrival in this turn, if there was one.
fn narrate(turn: &Value, step: u32) -> Result<()> {
    for outcome in turn["outcomes"].as_array().ok_or("Missing outcomes")? {
        if outcome["actual_departure_time"] == step {
            let key = outcome["key"].as_str().ok_or("Missing key")?;
            println!("{}  The car departs on the trip {key}.", clock(step));
        }
    }
    if turn["arrivals"].as_array().is_some_and(|a| !a.is_empty()) {
        // A vehicle that clears the road during a movement arrives at its end.
        println!("{}  The car arrives.", clock(step + 1));
    }
    Ok(())
}

/// Start again from nothing but the record and collect the same turns.
fn replay(network: &RoadNetwork, record: &[Submission], movements: usize) -> Result<Vec<String>> {
    let mut run = start(network)?;
    let mut record = record.iter().peekable();
    let mut turns = Vec::new();
    for _ in 0..movements {
        if let Some(group) = record.next_if(|group| Some(group.at) == run.next_step()) {
            run.submit(group.trips.clone())?;
        }
        turns.push(run.advance(2)?.to_string());
    }
    Ok(turns)
}

fn main() -> Result<()> {
    let network = street()?;
    let mut run = start(&network)?;
    let mut turns = Vec::new();
    run.submit([trip("to-work", "home", "work", 0)?])?;
    println!("{}  The run starts knowing one trip, to-work.", clock(0));

    let decision = 5 * STEPS_PER_MINUTE;
    for step in 0..8 * STEPS_PER_MINUTE {
        if step == decision {
            println!(
                "{}  The road has been empty for a while. The clock kept running.",
                clock(step)
            );
            let departure = step + STEPS_PER_MINUTE;
            run.submit([trip("back-home", "work", "home", departure)?])?;
            println!(
                "{}  The citizen decides to fetch a laptop and submits a new trip, \
                 back-home, to depart at {}.",
                clock(step),
                clock(departure)
            );
        }
        let turn = run.advance(1)?;
        narrate(&turn, step)?;
        turns.push(turn.to_string());
    }
    if !run.finished() {
        return Err("Expected both trips to finish by the end".into());
    }

    println!("\nThe run recorded when it was handed each trip:");
    for group in run.submissions() {
        for trip in &group.trips {
            println!("  {}  {}", clock(group.at), trip.id.key);
        }
    }
    let again = replay(&network, &run.submissions(), turns.len())?;
    if let Some(step) = (0..turns.len()).find(|&i| turns.get(i) != again.get(i)) {
        return Err(format!("The replay first differs at movement {step}").into());
    }
    println!(
        "A new run fed that record, with two workers, matched all {} turns byte for byte.",
        turns.len()
    );
    Ok(())
}
