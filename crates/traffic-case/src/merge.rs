//! Shared one-way motion for the eastbound merge and lane-policy comparisons.
use serde_json::Value;
mod motion;
mod policies;
mod policy_records;
mod records;
mod route_records;
mod routing;
use policies::Policy;
pub use policies::{Experiment, compare_lanes};
pub use routing::diversion;

#[derive(Clone, Debug)]
struct Request {
    slot: usize,
    arrival: usize,
    lane: u8,
    length: f64,
    top: f64,
    id: String,
    kind: String,
}

struct Config {
    policy: Policy,
    requests: Vec<Request>,
    gap: f64,
    accel: f64,
    brake: f64,
    braking_delta: f64,
    epsilon: f64,
    change: f64,
    merge_start: f64,
    merge_end: f64,
    end: f64,
    lane_y: [f64; 3],
    max_steps: usize,
}

#[derive(Clone, Copy, Debug)]
struct Pose {
    slot: usize,
    lane: u8,
    target: Option<u8>,
    x: f64,
    y: f64,
    speed: f64,
}

struct Frame {
    test: Option<Value>,
    step: usize,
    vehicles: Vec<Pose>,
    events: Vec<Value>,
    offmap: usize,
    braking: Vec<usize>,
}

use crate::{identity, input};

fn number(value: &Value) -> Result<usize, String> {
    value
        .as_u64()
        .and_then(|n| usize::try_from(n).ok())
        .ok_or_else(|| "Expected an unsigned count".to_owned())
}

// Parse the decimal coefficient and exponent once, matching the v1 interchange contract.
fn decimal(value: &Value) -> Result<f64, String> {
    let coefficient = value["coefficient"].as_i64().ok_or("Missing coefficient")?;
    let exponent = value["exponent"].as_i64().ok_or("Missing exponent")?;
    format!("{coefficient}e{exponent}")
        .parse::<f64>()
        .map_err(|e| e.to_string())
}

impl Config {
    fn load(doc: &Value) -> Result<Self, String> {
        let paths = &doc["body"]["paths"];
        let inputs = &doc["body"]["inputs"];
        let motion = &inputs["motion"];
        let mut requests = Vec::new();
        for trip in inputs["requests"]
            .as_array()
            .ok_or("Missing merge requests")?
        {
            let slot = number(&trip["slot"])?;
            if slot != requests.len() {
                return Err("Expected contiguous slots in manifest order".into());
            }
            let kind = trip["kind"].as_str().ok_or("Missing vehicle kind")?;
            requests.push(Request {
                slot,
                kind: kind.to_owned(),
                id: trip["id"]
                    .as_str()
                    .ok_or("Missing stable vehicle ID")?
                    .to_owned(),
                arrival: number(&trip["arrival"])?,
                lane: u8::try_from(number(&trip["lane"])?).map_err(|e| e.to_string())?,
                length: motion[format!("{kind}_length")]
                    .as_f64()
                    .ok_or("Missing body length")?,
                top: decimal(&motion[format!("{kind}_speed")])?,
            });
        }
        let mut lane_y = [0.0; 3];
        for (i, y) in lane_y.iter_mut().enumerate() {
            *y = paths["lanes"][(i + 1).to_string()]
                .as_f64()
                .ok_or("Missing lane coordinate")?;
        }
        Ok(Self {
            policy: Policy::Mandatory,
            requests,
            lane_y,
            gap: decimal(&motion["gap"])?,
            accel: decimal(&motion["accel"])?,
            brake: decimal(&motion["brake"])?,
            braking_delta: decimal(&motion["braking_delta"])?,
            epsilon: decimal(&motion["stop_epsilon"])?,
            change: decimal(&motion["change_distance"])?,
            merge_start: inputs["required_change"]["start"]
                .as_f64()
                .ok_or("Missing merge start")?,
            merge_end: paths["merge_end"].as_f64().ok_or("Missing lane end")?,
            end: paths["length"].as_f64().ok_or("Missing corridor length")?,
            max_steps: number(&motion["max_steps"])?,
        })
    }
}

/// Execute the bounded, mandatory eastbound merge. The v2 setup record includes
/// the final step, so complete the run before emitting the first record.
pub fn run(bytes: &[u8]) -> Result<Vec<Value>, String> {
    let mut doc = input::parse(bytes)?;
    input::validate(&doc)?;
    if doc["case"] != "merge" {
        return Err("Expected the portable merge case".into());
    }
    identity::regenerate(&mut doc)?;
    let cfg = Config::load(&doc)?;
    let frames = motion::run(&cfg)?;
    records::project(&doc, &cfg, &frames)
}
