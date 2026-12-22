//! Emit one VehicleTrip v1 proposal per line without starting an engine.
use citiesspire_traffic_demand::Profile;
use std::io::{self, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let school = Profile {
        source: "school",
        origin: "oak.entry",
        destination: "campus.exit",
        vehicle_type: "car",
        steps_per_interval: 1,
        counts: &[2, 0, 1],
    };
    let mut output = io::stdout().lock();
    for proposal in school.generate(42)? {
        writeln!(output, "{}", proposal.to_value())?;
    }
    Ok(())
}
