//! Shared one-way motion for the eastbound merge and lane-policy comparisons.
use serde_json::Value;
mod busy_records;
pub mod corridor;
mod motion;
mod policies;
mod policy_records;
mod receiver;
mod records;
mod route_records;
mod routing;
pub mod scaling;
pub mod stream;
mod west;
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
    receiver_release: Option<usize>,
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
            receiver_release: None,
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

/// Drive the #0076 burst on dedicated native workers. Ownership and
/// timing evidence are separate from canonical traffic observations.
pub fn handoff(seed: i64, policy: &str) -> Result<(Vec<Value>, Value), String> {
    if !matches!(policy, "one" | "fixed" | "shifted") || seed.unsigned_abs() >= (1_u64 << 53) {
        return Err("Expected one, fixed or shifted and a portable seed".into());
    }
    let cfg = busy_records::config(seed)?;
    let (frames, audit) = motion::run_team(&cfg, policy)?;
    let turns = busy_records::project(seed, &cfg, &frames)?;
    Ok((turns, audit))
}

/// Execute the bounded, mandatory eastbound merge. The v2 setup record includes
/// the final step, so complete the run before emitting the first record.
pub fn run(bytes: &[u8]) -> Result<Vec<Value>, String> {
    crossing(bytes, None)
}

/// Run the validated crossing with a bounded lane-two receiving pocket.
pub fn spillback(bytes: &[u8], mode: &str) -> Result<Vec<Value>, String> {
    let release = match mode {
        "open" => 0,
        "held" => 980,
        _ => return Err("Expected spillback mode open or held".into()),
    };
    crossing(bytes, Some(release))
}

fn crossing(bytes: &[u8], release: Option<usize>) -> Result<Vec<Value>, String> {
    let mut doc = input::parse(bytes)?;
    input::validate(&doc)?;
    if doc["case"] != "merge" {
        return Err("Expected the portable merge case".into());
    }
    identity::regenerate(&mut doc)?;
    let mut cfg = Config::load(&doc)?;
    cfg.receiver_release = release;
    let frames = motion::run(&cfg)?;
    records::project(&doc, &cfg, &frames)
}

#[cfg(test)]
mod spillback_tests {
    use super::*;

    #[test]
    fn spillback_replays_drains_and_projects_receiver_each_step() -> Result<(), String> {
        let bytes = include_bytes!("../../../prototypes/milestones/fixtures/v1/merge.json");
        for mode in ["open", "held"] {
            let rows = spillback(bytes, mode)?;
            assert_eq!(rows, spillback(bytes, mode)?);
            let release = if mode == "held" { 980 } else { 0 };
            assert_eq!(rows[0]["setup"]["inputs"]["receiver"]["release"], release);
            let mut previous = Vec::new();
            for row in &rows {
                let sample = &row["state"]["sample"];
                let vehicles = sample["vehicles"].as_array().ok_or("Missing vehicles")?;
                let occupants: Vec<_> = vehicles
                    .iter()
                    .filter(|v| {
                        let x = v["x"].as_f64().unwrap_or(0.0);
                        v["lane"] == 2
                            && x >= 1280.0
                            && x - v["length"].as_f64().unwrap_or(0.0) < 1355.0
                    })
                    .map(|v| v["slot"].clone())
                    .collect();
                assert!(occupants.len() <= 3);
                let receiver = &sample["receiver"];
                assert_eq!(receiver["used"], occupants.len());
                assert_eq!(receiver["free"], 3 - occupants.len());
                assert_eq!(
                    receiver["open"],
                    row["tick"].as_u64().unwrap_or(0) >= release
                );
                let entered: Vec<_> = occupants
                    .iter()
                    .filter(|slot| !previous.contains(*slot))
                    .cloned()
                    .collect();
                let cleared: Vec<_> = previous
                    .iter()
                    .filter(|slot| !occupants.contains(*slot))
                    .cloned()
                    .collect();
                assert_eq!(receiver["entered"], serde_json::json!(entered));
                assert_eq!(receiver["cleared"], serde_json::json!(cleared));
                previous = occupants;
            }
            let last = &rows.last().ok_or("Missing final frame")?["state"]["sample"];
            assert_eq!(last["counts"]["completed"], 10);
            for key in [
                "identity_continuity",
                "segment_continuity",
                "no_jumps",
                "safe_gap",
            ] {
                assert_eq!(last["summary"]["checks"][key], true);
            }
        }
        assert!(spillback(bytes, "other").is_err());
        Ok(())
    }
}
