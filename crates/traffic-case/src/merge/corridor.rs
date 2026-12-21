//! A bounded composition of #0065, #0068 and disjoint #0070 paths.
//! The two directions have no shared conflict. Commit by step, then slot.
mod network;
pub mod recovery;
use super::{Config, Request, motion, number, policies::STEPS, records::rounded, west};
use crate::identity::entity_id;
use network::Network;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

const MERGE: &[u8] = include_bytes!("../../../../prototypes/milestones/fixtures/v1/merge.json");
const WEST_OPEN: usize = 800;
const LOCAL_BASE: usize = 20;
const EAST_ENDS: [f64; 7] = [380., 760., 900., 1280., 1355., 1430., 1500.];
const WEST_ENDS: [f64; 5] = [220., 600., 740., 1120., 1500.];

/// The complete #0070 inventory, with all legal gateway paths reconstructed.
pub(crate) fn workday_layout() -> Result<Value, String> {
    Ok(Network::load()?.layout)
}

/// Bind each peak lane to a path reconstructed from the accepted inventory.
/// The peak uses the workday's distance assumptions along these connections.
pub(crate) fn peak_paths() -> Result<Value, String> {
    let net = Network::load()?;
    let west = net
        .west
        .iter()
        .map(|&k| net.path(k))
        .collect::<Result<Vec<_>, _>>()?;
    let mut east = Vec::new();
    for (i, sink) in [
        "east.oakland.receiving.1",
        "east.oakland.receiving.2",
        "east.oakland.receiving.3",
        "east.oakland.ramp.1",
        "east.branch.1",
    ]
    .iter()
    .enumerate()
    {
        let source = format!("east.sf.approach.{}", i + 1);
        let path = net.layout["paths"]
            .as_array()
            .ok_or("Missing paths")?
            .iter()
            .filter_map(Value::as_array)
            .find(|path| {
                path.first().is_some_and(|k| k == &source)
                    && path.last().is_some_and(|k| k == *sink)
            })
            .ok_or("Unreachable peak exit")?;
        east.push(path.as_slice());
    }
    let mut used = BTreeSet::new();
    for (side, paths) in [("west", &west), ("east", &east)] {
        for (i, path) in paths.iter().enumerate() {
            let deck = format!("{side}.deck.D{}.part.2", i + 1);
            if !path.iter().any(|k| k == &deck)
                || path
                    .iter()
                    .any(|k| k.as_str().is_none_or(|name| !used.insert(name)))
            {
                return Err("Peak schedules require disjoint verified paths".into());
            }
        }
    }
    let ids = used
        .into_iter()
        .map(|key| (key.to_owned(), net.layout["links"][key]["id"].clone()))
        .collect::<serde_json::Map<_, _>>();
    Ok(json!({"west":west,"east":east,"ids":ids}))
}

fn array(v: &Value) -> Result<&[Value], String> {
    v.as_array()
        .map(Vec::as_slice)
        .ok_or_else(|| "Missing corridor array".into())
}

struct Stream {
    cfg: Config,
    state: motion::MotionState,
}

impl Stream {
    fn new(cfg: Config) -> Self {
        Self {
            state: motion::MotionState::new(&cfg),
            cfg,
        }
    }

    fn advance(&mut self, step: usize, open: usize) -> Result<Option<super::Frame>, String> {
        if self.state.completed == self.cfg.requests.len() {
            return Ok(None);
        }
        self.state.advance(&self.cfg, step, open).map(Some)
    }
}

struct Local {
    slot: usize,
    id: String,
    route: usize,
    ends: Vec<f64>,
    stream: Stream,
}

impl Local {
    fn new(net: &Network, i: usize, doc: &Value) -> Result<Self, String> {
        let slot = LOCAL_BASE + i;
        let route = net.local[i];
        let ends = net.lengths(route)?;
        let id = entity_id(42, "coverage-probes", "vehicle", &json!(net.path(route)?))?;
        let mut cfg = Config::load(doc)?;
        cfg.requests = vec![Request {
            slot: 0,
            lane: 1,
            arrival: 0,
            kind: "car".to_owned(),
            length: 14.0,
            top: 3.5,
            id: id.clone(),
        }];
        cfg.end = *ends.last().ok_or("Empty local path")?;
        Ok(Self {
            slot,
            id,
            route,
            ends,
            stream: Stream::new(cfg),
        })
    }

    fn vehicle(&self, net: &Network, pose: &super::Pose) -> Result<Value, String> {
        let mut row = json!({"id":self.id,"slot":self.slot,"kind":"car",
            "lane":1,"lanes":[1],"target":null,"x":rounded(pose.x)?,"y":0.0,
            "speed":rounded(pose.speed)?,"stopped":pose.speed<=0.0,"length":14.0});
        locate(net, &mut row, "east", &[self.route], &self.ends)?;
        Ok(row)
    }

    fn append(
        &mut self,
        net: &Network,
        step: usize,
        rows: &mut Vec<Value>,
        events: &mut Vec<Value>,
    ) -> Result<(), String> {
        if let Some(frame) = self.stream.advance(step, 0)? {
            if let Some(pose) = frame.vehicles.first() {
                rows.push(self.vehicle(net, pose)?);
            } else {
                events.push(json!({"slot":self.slot,"event":"complete"}));
            }
        }
        Ok(())
    }
}

// Every lane held by a changing vehicle can span two longitudinal sections.
// Follow the directed chain until the *rear* clears its last section.
fn locate(
    net: &Network,
    row: &mut Value,
    direction: &str,
    routes: &[usize],
    ends: &[f64],
) -> Result<(), String> {
    let x = row["x"].as_f64().ok_or("Missing front")?;
    let rear = x - row["length"].as_f64().ok_or("Missing length")?;
    let mut held = Vec::new();
    let mut section = None;
    for lane in array(&row["lanes"])? {
        let i = number(lane)?.checked_sub(1).ok_or("Invalid lane")?;
        let route = *routes.get(i).ok_or("Unrouted lane")?;
        let path = net.path(route)?;
        if path.len() != ends.len() {
            return Err("Unexpected section count".into());
        }
        let mut start = 0.0;
        for (key, &end) in path.iter().zip(ends) {
            // Motion retires at full precision. A still-live rear can
            // round onto the terminal boundary in the public pose.
            let terminal = Some(key) == path.last();
            if x >= start && (rear < end || (terminal && (rear - end).abs() <= 5.1e-8)) {
                let k = key.as_str().ok_or("Bad route")?;
                held.push(&net.layout["links"][k]["id"]);
                if section.is_none() && (x < end || terminal) {
                    section = Some(k)
                }
            }
            start = end;
        }
    }
    row["direction"] = json!(direction);
    row["section"] = json!(section.ok_or("Missing front section")?);
    row["held"] = json!(held);
    Ok(())
}

fn trip(slot: usize, arrival: usize, kind: &str, id: &str, route: usize) -> Result<Value, String> {
    let direction = if slot >= 100 { "west" } else { "east" };
    let citizen = entity_id(
        42,
        "native-corridor-v1",
        "citizen",
        &json!([direction, slot]),
    )?;
    Ok(json!({"slot":slot,"direction":direction,"arrival":arrival,
        "created_tick":arrival/STEPS,"created_substep":arrival%STEPS,"id":id,"type":"vehicle",
        "kind":kind,"initial_path":route,"driver":{"type":"citizen","id":citizen,
        "created_tick":arrival/STEPS,"created_substep":arrival%STEPS}}))
}

fn manifest(net: &Network, doc: &Value, local: &[Local]) -> Result<Vec<Value>, String> {
    let mut trips = Vec::new();
    for r in Config::load(doc)?.requests {
        trips.push(trip(
            r.slot,
            r.arrival,
            &r.kind,
            &r.id,
            net.east[usize::from(r.lane - 1)],
        )?);
    }
    for extra in local {
        trips.push(trip(extra.slot, 0, "car", &extra.id, extra.route)?);
    }
    for (i, (at, lane)) in west::ARRIVALS.into_iter().enumerate() {
        let id = entity_id(42, "two-way-bridge-v001", "vehicle", &json!(["west", i]))?;
        let kind = if i == 1 { "truck" } else { "car" };
        trips.push(trip(
            100 + i,
            at,
            kind,
            &id,
            net.west[usize::from(lane - 1)],
        )?);
    }
    for request in &mut trips {
        let path = if request["slot"] == 101 {
            net.west[usize::from(net.target - 1)]
        } else {
            number(&request["initial_path"])?
        };
        request["destination"] = net.path(path)?.last().ok_or("Missing destination")?.clone();
    }
    Ok(trips)
}

struct Ledger {
    arrived: BTreeMap<usize, usize>,
    waiting: BTreeMap<usize, usize>,
    prior: BTreeMap<usize, String>,
}

impl Ledger {
    fn new() -> Self {
        Self {
            arrived: BTreeMap::new(),
            waiting: BTreeMap::new(),
            prior: BTreeMap::new(),
        }
    }
    fn account(
        &mut self,
        trips: &[Value],
        sample: &mut Value,
        offmap: usize,
    ) -> Result<(), String> {
        let step = number(&sample["step"])?;
        let mut live = BTreeSet::new();
        let mut stopped = 0;
        let mut waiting = 0;
        let mut requested = 0;
        let mut outcomes = Vec::new();
        for row in array(&sample["vehicles"])? {
            let slot = number(&row["slot"])?;
            if !live.insert(slot)
                || self.arrived.contains_key(&slot)
                || !trips
                    .iter()
                    .any(|t| t["slot"] == slot && t["id"] == row["id"] && t["kind"] == row["kind"])
            {
                return Err("Missing, duplicate or retired vehicle".into());
            }
            self.prior.insert(
                slot,
                row["section"].as_str().ok_or("Missing section")?.to_owned(),
            );
            if row["stopped"] == true {
                stopped += 1;
                *self.waiting.entry(slot).or_default() += 1;
            }
        }
        for event in array(&sample["events"])? {
            if event["event"] == "complete" {
                let slot = number(&event["slot"])?;
                if live.contains(&slot) || self.arrived.insert(slot, step).is_some() {
                    return Err("Invalid retirement".into());
                }
            }
        }
        for t in trips {
            let slot = number(&t["slot"])?;
            let arrival = number(&t["arrival"])?;
            if arrival > step {
                continue;
            }
            requested += 1;
            if let Some(&end) = self.arrived.get(&slot) {
                let sink = &t["destination"];
                if self.prior.get(&slot).map(String::as_str) != sink.as_str() {
                    return Err(format!("Wrong destination for {slot}"));
                }
                if self.arrived.len() == trips.len() {
                    outcomes.push(json!({"slot":slot,"id":t["id"],"destination":sink,"exit_step":end,
                        "travel":end+1-arrival,"waiting":self.waiting.get(&slot).copied().unwrap_or(0)}));
                }
            } else if !live.contains(&slot) {
                if self.prior.contains_key(&slot) {
                    return Err("Vanished vehicle".into());
                }
                *self.waiting.entry(slot).or_default() += 1;
            }
            waiting += self.waiting.get(&slot).copied().unwrap_or(0);
        }
        let completed = self.arrived.len();
        if requested != live.len() + completed + offmap {
            return Err("Unbalanced corridor ledger".into());
        }
        sample["counts"] = json!({"requested":requested,"active":live.len(),"offmap":offmap,
            "completed":completed,"unfinished":trips.len()-completed,"queued":offmap+stopped,"waiting":waiting});
        if !outcomes.is_empty() {
            sample["outcomes"] = json!(outcomes)
        }
        Ok(())
    }
}

/// Own the section claims, local links and trip accounts at the last commit.
/// No region or lane retains an observation history for recovery.
struct Crossing {
    net: Network,
    local: Vec<Local>,
    trips: Vec<Value>,
    ledger: Ledger,
}

impl Crossing {
    fn setup(&self, duration: usize, east_release: usize) -> Value {
        json!({"scenario":"native_corridor","steps_per_tick":STEPS,"duration":duration,
            "layout":self.net.layout,"demand":self.trips,"inputs":{"version":1,"east_ends":EAST_ENDS,
            "west_ends":WEST_ENDS,"east_release":east_release,"west_release":WEST_OPEN,
            "truck_target":self.net.target,"change_at":710,"capacity":3}})
    }

    fn new(net: Network, doc: &Value) -> Result<Self, String> {
        let local = (0..net.local.len())
            .map(|i| Local::new(&net, i, doc))
            .collect::<Result<Vec<_>, _>>()?;
        let trips = manifest(&net, doc, &local)?;
        Ok(Self {
            net,
            local,
            trips,
            ledger: Ledger::new(),
        })
    }

    fn commit(
        &mut self,
        step: usize,
        east: Option<&Value>,
        westbound: Option<&Value>,
    ) -> Result<Value, String> {
        let Self {
            net,
            local,
            trips,
            ledger,
        } = self;
        let mut rows = Vec::new();
        let mut events = Vec::new();
        let mut offmap = 0;
        let mut receiver = json!({"free":3,"used":0,"deck_queue":0,"leader":null,"open":true,"entered":[],"cleared":[]});
        if let Some(f) = east {
            offmap += number(&f["counts"]["offmap"])?;
            receiver = f["receiver"].clone();
            events.extend_from_slice(array(&f["events"])?);
            for body in array(&f["vehicles"])? {
                let mut row = body.clone();
                for key in [
                    "lane_id",
                    "lane_ids",
                    "segment",
                    "segments",
                    "segment_id",
                    "segment_ids",
                ] {
                    row.as_object_mut().ok_or("Missing east body")?.remove(key);
                }
                locate(net, &mut row, "east", &net.east, &EAST_ENDS)?;
                rows.push(row);
            }
        }
        for extra in local {
            extra.append(net, step, &mut rows, &mut events)?
        }
        if let Some(f) = westbound {
            offmap += number(&f["offmap"])?;
            events.extend_from_slice(array(&f["events"])?);
            for body in array(&f["vehicles"])? {
                let mut row = body.clone();
                locate(net, &mut row, "west", &net.west, &WEST_ENDS)?;
                rows.push(row);
            }
        }
        let mut sample = json!({"step":step,"substep":step%STEPS,"vehicles":rows,"events":events,
            "west_open":step>=WEST_OPEN,"receiver":receiver});
        ledger.account(trips, &mut sample, offmap)?;
        Ok(
            json!({"schema":"citiesspire.turn.v2","scenario":"native_corridor","seed":42,
            "event":"native_corridor_frame","tick":step,"substep":step%STEPS,"case":{},"road_ids":{},
            "state":{"sample":sample}}),
        )
    }
}

/// The additional trips only occupy paths disjoint from the two reference
/// streams and each other. Both worker schedules commit in the same order.
pub fn run(mode: &str, workers: usize) -> Result<Vec<Value>, String> {
    if !matches!(mode, "held" | "open") || !matches!(workers, 1 | 2) {
        return Err("Invalid corridor mode or workers".into());
    }
    let net = Network::load()?;
    let (east, westbound) = if workers == 1 {
        (
            super::spillback(MERGE, mode)?,
            west::run(net.target, WEST_OPEN)?,
        )
    } else {
        std::thread::scope(|s| -> Result<_, String> {
            let w = s.spawn(|| west::run(net.target, WEST_OPEN));
            let e = super::spillback(MERGE, mode)?;
            Ok((e, w.join().map_err(|_| "West worker failed")??))
        })?
    };
    let doc = crate::input::parse(MERGE)?;
    let mut crossing = Crossing::new(net, &doc)?;
    let duration = east.len().max(westbound.len()) - 1;
    let mut turns = Vec::new();
    for step in 0..=duration {
        turns.push(crossing.commit(
            step,
            east.get(step).map(|t| &t["state"]["sample"]),
            westbound.get(step),
        )?);
    }
    if crossing.ledger.arrived.len() != crossing.trips.len() {
        return Err("Corridor did not drain".into());
    }
    turns[0]["setup"] = crossing.setup(duration, if mode == "held" { 980 } else { 0 });
    Ok(turns)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_a_live_terminal_pose_can_round_to_the_last_boundary() -> Result<(), String> {
        let net = Network::load()?;
        let mut row = json!({"lanes":[1],"x":1514.0,"length":14.0});
        locate(&net, &mut row, "east", &net.east, &EAST_ENDS)?;
        assert_eq!(row["section"], "east.oakland.receiving.2");
        row["x"] = json!(1514.001);
        assert!(locate(&net, &mut row, "east", &net.east, &EAST_ENDS).is_err());
        row["x"] = json!(394.0);
        locate(&net, &mut row, "east", &net.east, &EAST_ENDS)?;
        assert_eq!(array(&row["held"])?.len(), 1);
        Ok(())
    }
}
