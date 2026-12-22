//! A morning on a small highway that is not the Bay Bridge. Does metering the
//! on-ramp help the drivers already on the highway, and what does it cost the
//! drivers on the ramp? Same trips and seed, with one rule changed.
#![forbid(unsafe_code)]
use citiesspire_traffic_sim::{
    Connection, Gate, Lane, Link, LinkId, Node, NodeId, RoadNetwork, RunRules, SimulationRun,
    TripKey, TripProposal, VehicleTrip, admission::Status,
};
use std::collections::BTreeMap;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

/// Names the map, so that its nodes and links get IDs of their own.
const MAP: &str = "highway";

const SEED: i64 = 42;
const STEPS_PER_SECOND: u32 = 12;
const VEHICLES: u32 = 600;

/// Two highway lanes. The ramp joins the right lane, and all traffic leaves
/// through an exit that cannot keep up.
fn highway() -> Result<RoadNetwork> {
    let link = |key: &str, from: &str, to: &str, meters: i32, lanes| Link {
        id: LinkId::named(MAP, key),
        name: Some(key.into()),
        from: NodeId::named(MAP, from),
        to: NodeId::named(MAP, to),
        length_mm: meters * 1_000,
        lanes: Lane::numbered(lanes),
    };
    let join = |from_link: &str, from_lane, to_link: &str, to_lane| Connection {
        from_link: LinkId::named(MAP, from_link),
        from_lane,
        to_link: LinkId::named(MAP, to_link),
        to_lane,
    };
    Ok(RoadNetwork::connected(
        ["suburb", "ramp", "merge", "downtown"]
            .map(|name| Node::named(MAP, name))
            .into(),
        vec![
            link("highway", "suburb", "merge", 1_500, 2),
            link("onramp", "ramp", "merge", 300, 1),
            link("downtown", "merge", "downtown", 1_000, 2),
        ],
        vec![
            join("highway", 1, "downtown", 1),
            join("highway", 2, "downtown", 2),
            join("onramp", 1, "downtown", 2),
        ],
    )?)
}

/// One driver in three starts on the ramp, and one vehicle in ten is a truck.
fn trips() -> impl Iterator<Item = TripProposal> {
    (0..VEHICLES).map(|i| TripProposal {
        id: TripKey {
            source: "commuters".into(),
            key: format!("{i:04}"),
        },
        trip: VehicleTrip {
            origin: if i % 3 == 0 { "ramp" } else { "suburb" }.into(),
            destination: "downtown".into(),
            vehicle_type: if i % 10 == 0 { "truck" } else { "car" }.into(),
            desired_departure_time: i * 10,
            vehicle_id: None,
            traveler_ids: vec![],
        },
    })
}

/// Average minutes from the desired departure to arrival, by origin, and the
/// movement at which the road was clear.
fn measure(network: &RoadNetwork, metered: bool) -> Result<(BTreeMap<String, f64>, u32)> {
    let mut rules = RunRules {
        world: "highway".into(),
        sources: ["commuters".into()].into(),
        vehicle_types: ["car".into(), "truck".into()].into(),
        exit_gates: vec![Gate {
            nodes: [NodeId::named(MAP, "downtown")].into(),
            cars_per_hour: 3_600,
        }],
        ..Default::default()
    };
    if metered {
        rules.entry_gates.push(Gate {
            nodes: [NodeId::named(MAP, "ramp")].into(),
            cars_per_hour: 600,
        });
    }
    let mut run = SimulationRun::new(network, rules, SEED)?;
    run.submit(trips())?;
    let mut arrived = BTreeMap::new();
    while !run.finished() {
        let movement = run.step(1)?;
        for vehicle in &movement.arrivals {
            // A vehicle arrives at the end of the movement that clears it.
            arrived.insert(*vehicle, movement.step + 1);
        }
    }
    let nodes = network.nodes().iter();
    let names: BTreeMap<_, _> = nodes.map(|node| (node.id, node.label())).collect();
    let mut totals = BTreeMap::<String, (u32, u32)>::new();
    for outcome in run.outcomes() {
        let trip = run.trip(&outcome.id).ok_or("Missing trip")?;
        let Status::Admitted(_) = outcome.status else {
            return Err("Expected every trip to be served".into());
        };
        let end = arrived[&outcome.vehicle_id.ok_or("Missing vehicle")?];
        let origin = trip.origin.node().ok_or("Unknown origin")?;
        let (time, count) = totals.entry(names[&origin].clone()).or_default();
        *time += end - trip.desired_departure_time;
        *count += 1;
    }
    let minutes = |(time, count): (u32, u32)| {
        f64::from(time) / f64::from(count) / f64::from(STEPS_PER_SECOND) / 60.0
    };
    let averages = totals.into_iter().map(|(k, v)| (k, minutes(v))).collect();
    Ok((averages, run.next_step().ok_or("Clock exhausted")?))
}

fn main() -> Result<()> {
    let network = highway()?;
    println!("{VEHICLES} vehicles head downtown. A third of them use the ramp.\n");
    println!(
        "{:<16}{:>12}{:>12}{:>14}",
        "Ramp", "Highway", "Ramp", "Road clear"
    );
    for (name, metered) in [("Open", false), ("Metered", true)] {
        let (average, clear) = measure(&network, metered)?;
        println!(
            "{name:<16}{:>8.1} min{:>8.1} min{:>10.1} min",
            average["suburb"],
            average["ramp"],
            f64::from(clear) / f64::from(STEPS_PER_SECOND) / 60.0
        );
    }
    println!("\nTimes run from when each driver wanted to leave until they arrived.");
    println!("The numbers show how the model behaves. They do not predict a real ramp.");
    Ok(())
}
