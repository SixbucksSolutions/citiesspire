//! Seeded #0073 and #0069 driver inputs. No recording or reference data
//! is needed by the standalone executable.

use super::{Config, Request, motion, policy_records};
use crate::identity::{LaneId, VehicleId};
use serde_json::{Value, json};

pub(super) const STEPS: usize = 12;
pub(super) const STOP_X: u32 = 125;
pub(super) const OPEN: usize = 230;
pub(super) const FORK: u32 = 480;
pub(super) const WEST_GATE: u32 = 1260;
pub(super) const WEST_SLOT_BASE: usize = 100;
pub(super) const LANE_SPACING: f64 = 24.0;
const START: u32 = 55;
pub(super) const PATIENCE: usize = 8;
pub(super) const THRESHOLD: u32 = 12;
pub(super) const COOLDOWN: usize = 40;
pub(super) const ROOM_GAIN: u32 = 20;
const MERGE_END: u32 = 350;
const PASS_END: u32 = 420;
const WEAVE_END: u32 = 650;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Experiment {
    Passing,
    Weave,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Policy {
    Mandatory,
    Diversion,
    Passing { enabled: bool },
    Weave,
    West { destination: u8 },
    Ring { permit: Option<usize> },
}

pub(super) fn wants_exit(slot: usize) -> bool {
    // The focus car and ramp truck are bound for lane 2. Truck 1 continues.
    slot != 1
}

pub(super) fn last_start(cfg: &Config, r: &Request) -> f64 {
    f64::from(FORK) - cfg.change - r.length - r.top
}

impl Experiment {
    fn world(self) -> &'static str {
        match self {
            Self::Passing => "queued_merge",
            Self::Weave => "exit_weave",
        }
    }

    pub(super) fn config(self, seed: i64, alternative: bool) -> Result<Config, String> {
        let arrivals: &[(usize, u8, &str)] = match self {
            Self::Passing => &[
                (50, 3, "car"),
                (0, 2, "truck"),
                (90, 2, "car"),
                (91, 2, "car"),
                (92, 2, "car"),
            ],
            Self::Weave => &[
                (30, 1, "car"),
                (4, 1, "truck"),
                (usize::from(alternative), 3, "truck"),
            ],
        };
        let mut requests = Vec::new();
        for (slot, &(arrival, lane, kind)) in arrivals.iter().enumerate() {
            let (length, top) = if kind == "truck" {
                (24.0, 1.8)
            } else {
                (14.0, 3.5)
            };
            requests.push(Request {
                slot,
                arrival,
                lane,
                length,
                top,
                kind: kind.to_owned(),
                id: VehicleId::create(seed, self.world(), &json!(slot))?,
            });
        }
        let (policy, end) = match self {
            Self::Passing => (
                Policy::Passing {
                    enabled: alternative,
                },
                PASS_END,
            ),
            Self::Weave => (Policy::Weave, WEAVE_END),
        };
        Ok(Config {
            receiver_release: None,
            policy,
            requests,
            gap: 7.0,
            accel: 0.12,
            brake: 0.32,
            braking_delta: 0.025,
            epsilon: 1e-9,
            change: 72.0,
            merge_start: f64::from(START),
            merge_end: f64::from(MERGE_END),
            end: f64::from(end),
            lane_y: [0.0, 24.0, 48.0],
            max_steps: 1600,
        })
    }

    fn demand(self, cfg: &Config) -> Vec<Value> {
        cfg.requests.iter().map(|r|{
            let mut row=json!({"slot":r.slot,"id":r.id,"arrival":r.arrival,"lane":r.lane,
                "kind":r.kind,"created_tick":r.arrival/STEPS,"created_substep":r.arrival%STEPS,
                "route":if self==Self::Weave && wants_exit(r.slot) {"exit"} else {"through"}});
            match self{
                Self::Passing=>row["profile"]=json!({"threshold":THRESHOLD,"patience":PATIENCE,"cooldown":COOLDOWN,"mixed":false}),
                Self::Weave=>row["type"]=json!("vehicle"),
            }
            row
        }).collect()
    }

    fn setup(self, seed: i64, base: &Config, candidate: &Config) -> Result<Value, String> {
        let mut lanes = Vec::new();
        for (n, role) in (1..=3).zip(["through", "exit", "ramp"]) {
            let mut lane = json!({"lane":n,"type":"lane","created_tick":0,"created_substep":0,
                "id":LaneId::create(seed,self.world(),&json!(n))?});
            match self {
                Self::Passing => lane["end"] = json!(if n == 3 { MERGE_END } else { PASS_END }),
                Self::Weave => lane["role"] = json!(role),
            }
            lanes.push(lane);
        }
        Ok(match self {
            Self::Passing => json!({"scenario":"passing_lane","steps_per_tick":STEPS,
                "demand":self.demand(base),"layout":{"lanes":lanes,"stop_x":STOP_X},
                "inputs":{"baseline":passing_inputs(base),"candidate":passing_inputs(candidate)}}),
            Self::Weave => json!({"scenario":"exit_weave","steps_per_tick":STEPS,
                "layout":{"length":WEAVE_END,"fork":FORK,"merge_end":MERGE_END,"last_start":last_start(base,&base.requests[0]),"lanes":lanes},
                "inputs":{"model":"exit-weave-v1","gap":base.gap,"brake_limit":base.brake,
                "change_distance":base.change,"rear_exit":true,
                "requests":{"open":self.demand(base),"closed":self.demand(candidate)}}}),
        })
    }
}

fn passing_inputs(cfg: &Config) -> Value {
    let enabled = cfg.policy == Policy::Passing { enabled: true };
    json!({"model":"passing-lane-v001","open_step":OPEN,"motion":if enabled {"solo"}else{"required"},
        "gap":cfg.gap,"change":cfg.change,"rear_exit":true,"acceleration":cfg.accel,"brake_limit":cfg.brake,
        "allow_pass":enabled,"optional_slot":0,"optional_horizon":PASS_END,"required_start":START,
        "optional_room_gain":ROOM_GAIN,"brake_start_delta":cfg.braking_delta,"identity_world":Experiment::Passing.world()})
}

/// Run both arms from separate initial states. Only the pass permission or
/// ramp arrival differs within a pair. All movement is computed here in Rust.
pub fn compare_lanes(case: Experiment, seed: i64) -> Result<Vec<Value>, String> {
    let base = case.config(seed, false)?;
    let candidate = case.config(seed, true)?;
    let setup = case.setup(seed, &base, &candidate)?;
    policy_records::project(
        seed,
        setup,
        &base,
        &motion::run(&base)?,
        &motion::run(&candidate)?,
    )
}
