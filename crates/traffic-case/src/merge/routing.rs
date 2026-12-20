//! The history-sensitive fork in #0074. See docs/native-route.md and
//! CREDITS.md for the petgraph boundary and junction-rule background.
use super::policies::STEPS;
use super::{Config, Policy, Pose, Request, motion, number, route_records};
use crate::{identity, input};
use petgraph::{Directed, Graph, algo::all_simple_paths, graph::NodeIndex};
use serde_json::{Value, json};
use std::collections::hash_map::RandomState;

pub(super) const SLOTS: [usize; 2] = [38, 60];
const FOCUS: usize = 1;
const APPROACH: u32 = 30;
const FORK: u32 = 230;
const RETURN: u32 = 350;
const RECEIVER: u32 = 500;
const GATE: u32 = 560;
const END: u32 = 600;
const OPEN: usize = 520;
// The public v2 case names one lane per logical link. 'track' is its
// physical lateral position. Lane 1 of surface runs on the second track.
type Lane = (&'static str, u8);
const ENTRY: Lane = ("us101", 1);
const JUNCTION: Lane = ("junction", 1);
const FREEWAY: Lane = ("freeway", 1);
const SURFACE: Lane = ("surface", 1);
const RECEIVING: Lane = ("receiver", 1);
type Path = Vec<Lane>;
type Ban = [Lane; 3];

// Explicit lane pairs. Sharing an intersection never creates a movement.
const CONNECTIONS: [(Lane, Lane); 5] = [
    (ENTRY, JUNCTION),
    (JUNCTION, FREEWAY),
    (JUNCTION, SURFACE),
    (FREEWAY, RECEIVING),
    (SURFACE, RECEIVING),
];

fn names(path: &[Lane]) -> Vec<&'static str> {
    path.iter().map(|lane| lane.0).collect()
}

#[derive(Clone, Copy)]
struct Road {
    lane: Lane,
    start: &'static str,
    end: &'static str,
    ticks: u32,
    track: u8,
}
type Network = Graph<Road, (), Directed>;

fn node(g: &Network, lane: Lane) -> Result<NodeIndex, String> {
    g.node_indices()
        .find(|i| g[*i].lane == lane)
        .ok_or_else(|| format!("Unknown lane {lane:?}"))
}

fn junction(connections: &[(Lane, Lane)]) -> Result<Network, String> {
    let mut g = Network::new();
    for (lane, start, end, ticks, track) in [
        (ENTRY, "origin", "approach", 1, 1),
        (JUNCTION, "approach", "fork", 5, 1),
        (FREEWAY, "fork", "join", 7, 1),
        (SURFACE, "fork", "join", 9, 2),
        (RECEIVING, "join", "destination", 3, 1),
    ] {
        g.add_node(Road {
            lane,
            start,
            end,
            ticks,
            track,
        });
    }
    for &(source, dest) in connections {
        let (a, b) = (node(&g, source)?, node(&g, dest)?);
        if g[a].end != g[b].start || g.contains_edge(a, b) {
            return Err(format!(
                "Invalid or duplicate connector {source:?} to {dest:?}"
            ));
        }
        g.add_edge(a, b, ());
    }
    for i in g.node_indices() {
        if g[i].lane != RECEIVING && g.neighbors(i).next().is_none() {
            return Err(format!("No continuation for {:?}", g[i].lane));
        }
    }
    Ok(g)
}

/// A state overlay on the immutable movement graph. Closing a lane
/// disables both entry and departure for new routes. The v2 turn list
/// records movements at the focal fork using their full approach history.
#[derive(Default)]
struct Restrictions {
    lanes: Vec<Lane>,
    turns: Vec<Ban>,
}

impl Restrictions {
    fn close(graph: &Network, closed: &[Lane]) -> Result<Self, String> {
        if closed.is_empty() {
            return Err("A closure must name at least one lane".into());
        }
        let mut lanes = closed.to_vec();
        lanes.sort_unstable();
        lanes.dedup();
        for &lane in &lanes {
            node(graph, lane)?;
        }
        let mut turns = Vec::new();
        for at in graph
            .node_indices()
            .filter(|&i| graph[i].lane.0 == JUNCTION.0)
        {
            for incoming in graph.neighbors_directed(at, petgraph::Incoming) {
                for dest in graph.neighbors(at) {
                    let movement = [graph[incoming].lane, graph[at].lane, graph[dest].lane];
                    if movement.iter().any(|lane| lanes.contains(lane)) {
                        turns.push(movement);
                    }
                }
            }
        }
        turns.sort_unstable();
        Ok(Self { lanes, turns })
    }

    fn blocks(&self, from: Lane, to: Lane) -> bool {
        self.lanes.contains(&from) || self.lanes.contains(&to)
    }
}

fn layout(graph: &Network, seed: i64) -> Result<Value, String> {
    let mut segments = Vec::new();
    let mut moves = json!({});
    for i in graph.node_indices() {
        let road = graph[i];
        let (key, lane) = road.lane;
        let id = identity::entity_id(seed, "integrated_diversion", "segment", &json!(key))?;
        segments.push(json!({"key":key,"start":road.start,"end":road.end,
            "ticks":road.ticks,"lane":lane,"capacity":1,"id":id,"type":"segment",
            "created_tick":0,"created_substep":0}));
        let mut targets: Vec<_> = graph.neighbors(i).map(|n| graph[n].lane.0).collect();
        targets.sort_unstable();
        if !targets.is_empty() {
            moves[key] = json!(targets);
        }
    }
    Ok(json!({"segments":segments,"movements":moves,
        "branch_lanes":{"freeway":graph[node(graph,FREEWAY)?].track,
                         "surface":graph[node(graph,SURFACE)?].track},
        "stations":[APPROACH,FORK,RETURN,RECEIVER,GATE,END]}))
}

/// This five-link DAG has at most two suffixes. petgraph enumerates them.
/// Keep the approach when testing new turns, but don't penalize a completed
/// turn if a restriction became known after crossing the fork.
fn plan(
    graph: &Network,
    prefix: &[Lane],
    restrictions: &Restrictions,
) -> Result<Option<Path>, String> {
    let (occupied, history) = prefix.split_last().ok_or("No occupied road")?;
    for pair in prefix.windows(2) {
        if !graph.contains_edge(node(graph, pair[0])?, node(graph, pair[1])?) {
            return Err("Disconnected road history".into());
        }
    }
    let start = node(graph, *occupied)?;
    let goal = node(graph, RECEIVING)?;
    if start == goal {
        return Ok(Some(prefix.to_vec()));
    }
    let candidates =
        all_simple_paths::<Vec<NodeIndex>, _, RandomState>(graph, start, goal, 0, None);
    let best = candidates
        .filter_map(|suffix| {
            let mut path = history.to_vec();
            let mut cost = 0;
            for i in suffix {
                path.push(graph[i].lane);
                cost += graph[i].ticks;
                if path.len() > prefix.len()
                    && (restrictions.blocks(path[path.len() - 2], graph[i].lane)
                        || restrictions.turns.iter().any(|b| path.ends_with(b)))
                {
                    return None;
                }
            }
            Some((cost, path))
        })
        .min();
    Ok(best.map(|(_, path)| path))
}

#[derive(Default)]
struct Driver {
    history: Path,
    last_entry: usize,
    planned: Option<Path>,
}

pub(super) struct Routing {
    graph: Network,
    drivers: [Driver; 2],
    restriction: Restrictions,
    report_tick: usize,
    decision: usize,
    closure: usize,
}

impl Routing {
    pub(super) fn decide(
        &mut self,
        car: Pose,
        step: usize,
        events: &mut Vec<Value>,
    ) -> Result<Option<u8>, String> {
        let i = car.slot;
        let slot = SLOTS[i];
        let driver = &mut self.drivers[i];
        let new = driver.history.is_empty();
        if new {
            driver.history.push(ENTRY);
            driver.last_entry = step;
            events.push(json!({"slot":slot,"event":"enter","segment":"us101"}));
        }
        if new || (i == FOCUS && step == self.decision && !self.restriction.lanes.is_empty()) {
            let informed = step >= self.decision && !self.restriction.lanes.is_empty();
            let unrestricted = Restrictions::default();
            let active = if informed {
                &self.restriction
            } else {
                &unrestricted
            };
            let bans = &active.turns;
            driver.planned = plan(&self.graph, &driver.history, active)?;
            events.push(
                json!({"slot":slot,"event":"plan","prefix":names(&driver.history),
                "path":driver.planned.as_ref().map(|p|names(p)),
                "bans":bans.iter().map(|b|names(b)).collect::<Vec<_>>(),
                "report_tick":informed.then_some(self.report_tick)}),
            );
        }
        let Some(path) = &driver.planned else {
            return Ok(None);
        };
        let next = if car.x < f64::from(RETURN) {
            path[2]
        } else {
            RECEIVING
        };
        Ok(Some(self.graph[node(&self.graph, next)?].track))
    }

    pub(super) fn stranded(&self, i: usize) -> bool {
        self.drivers[i].planned.is_none()
    }

    pub(super) fn limit(&self, cfg: &Config, car: Pose, step: usize) -> f64 {
        let mut bound = if step < OPEN {
            f64::from(GATE)
        } else {
            f64::INFINITY
        };
        if car.lane == 2 && car.target.is_none() {
            bound = bound
                .min(f64::from(RECEIVER) - cfg.change - cfg.requests[car.slot].length - cfg.gap);
        }
        bound - car.x
    }

    pub(super) fn entered(
        &mut self,
        car: Pose,
        step: usize,
        events: &mut Vec<Value>,
    ) -> Result<(), String> {
        let driver = &mut self.drivers[car.slot];
        let station = match driver.history.len() {
            1 => APPROACH,
            2 => FORK,
            3 => RECEIVER,
            _ => return Ok(()),
        };
        if car.x < f64::from(station) {
            return Ok(());
        }
        let path = driver.planned.as_ref().ok_or("No active plan")?;
        let next = *path
            .get(driver.history.len())
            .ok_or("Missing continuation")?;
        let prior = *driver.history.last().ok_or("Missing source lane")?;
        let from = node(&self.graph, prior)?;
        let to = node(&self.graph, next)?;
        if car.target.is_some()
            || car.lane != self.graph[to].track
            || !self.graph.contains_edge(from, to)
            || !path.starts_with(&driver.history)
        {
            return Err("Lane has not cleared into a legal continuation".into());
        }
        if step >= self.closure {
            // An occupant that legally entered before closure can clear the
            // lane into an open receiver. Never let a new arrival enter it.
            let draining = driver.last_entry < self.closure
                && self.restriction.lanes.contains(&prior)
                && !self.restriction.lanes.contains(&next);
            if !draining
                && (self.restriction.blocks(prior, next)
                    || self
                        .restriction
                        .turns
                        .iter()
                        .any(|ban| path[..=driver.history.len()].ends_with(ban)))
            {
                return Err("Cannot cross a closed connector".into());
            }
        }
        driver.last_entry = step;
        driver.history.push(next);
        events.push(json!({"event":"enter","slot":SLOTS[car.slot],"segment":next.0}));
        Ok(())
    }
}

/// Project the two #0074 requests from the validated v1 source. The original
/// 90-trip incident is a different model. Only warning timing may be edited.
pub fn diversion(bytes: &[u8], mode: &str) -> Result<Vec<Value>, String> {
    let graph = junction(&CONNECTIONS)?;
    let restriction = match mode {
        "original" => Restrictions::default(),
        "detour" => Restrictions::close(&graph, &[FREEWAY])?,
        "isolated" => Restrictions::close(&graph, &[FREEWAY, SURFACE])?,
        _ => return Err("Expected original, detour or isolated".into()),
    };
    let mut doc = input::parse(bytes)?;
    input::validate(&doc)?;
    if doc["case"] != "diversion" {
        return Err("Expected the portable diversion case".into());
    }
    identity::regenerate(&mut doc)?;
    let seed = doc["seed"].as_i64().ok_or("Missing seed")?;
    let inputs = &doc["body"]["inputs"];
    let commands = inputs["commands"]
        .as_array()
        .ok_or("Missing warning clock")?;
    let warn = commands
        .iter()
        .find(|c| c["action"] == "warn")
        .ok_or("Missing warning")?;
    let report_tick = number(&warn["after_tick"])?;
    if number(&inputs["steps_per_turn"])? != STEPS
        || number(&inputs["target_slot"])? != SLOTS[FOCUS]
    {
        return Err("Incompatible diversion input".into());
    }
    let trips = doc["body"]["creation"]["requests"]
        .as_array()
        .ok_or("Missing trips")?;
    let mut demand = Vec::new();
    let mut requests = Vec::new();
    let mut origin = None;
    for (slot, public) in SLOTS.into_iter().enumerate() {
        let mut trip = trips
            .iter()
            .find(|v| v["slot"] == public)
            .ok_or("Missing request")?
            .clone();
        let created = number(&trip["created_tick"])?;
        let arrival = created
            .checked_sub(*origin.get_or_insert(created))
            .ok_or("Invalid arrival")?
            * STEPS;
        let kind = trip["kind"].as_str().ok_or("Missing kind")?;
        let (length, top) = if kind == "truck" {
            (24.0, 1.8)
        } else {
            (14.0, 3.5)
        };
        requests.push(Request {
            slot,
            arrival,
            lane: 1,
            length,
            top,
            id: trip["id"].as_str().ok_or("Missing ID")?.to_owned(),
            kind: kind.to_owned(),
        });
        trip["arrival"] = json!(arrival);
        trip["lane"] = json!(1);
        trip["route"] = json!("through");
        demand.push(trip);
    }
    let first_tick = origin.ok_or("No origin tick")?;
    let report = (report_tick + 1)
        .checked_sub(first_tick)
        .ok_or("Warning precedes clock")?
        * STEPS;
    let closure = requests[FOCUS].arrival + 2 * STEPS;
    let cfg = Config {
        receiver_release: None,
        policy: Policy::Diversion,
        requests,
        gap: 7.0,
        accel: 0.12,
        brake: 0.32,
        braking_delta: 0.025,
        epsilon: 1e-9,
        change: 72.0,
        merge_start: 55.0,
        merge_end: f64::from(RETURN),
        end: f64::from(END),
        lane_y: [0.0, 24.0, 48.0],
        max_steps: 1201,
    };
    let bans = &restriction.turns;
    let setup = json!({"scenario":"integrated_diversion","steps_per_tick":STEPS,"demand":demand,
        "layout":layout(&graph,seed)?,
        "inputs":{"model":"integrated-diversion-v001","mode":mode,"first_tick":first_tick,
            "target_slot":SLOTS[FOCUS],"close_step":(!bans.is_empty()).then_some(closure),
            "blocked_movements":bans.iter().map(|b|names(b)).collect::<Vec<_>>(),"warn_after_tick":(!bans.is_empty()).then_some(report_tick),
            "open_step":OPEN,"order":"least cost then lexical path, front first then slot",
            "gap":cfg.gap,"change":cfg.change,"rear_exit":true,
            "acceleration":cfg.accel,"brake_limit":cfg.brake}});
    let mut routes = Routing {
        graph,
        restriction,
        drivers: Default::default(),
        report_tick,
        decision: closure.max(report),
        closure,
    };
    let frames = motion::simulate(&cfg, Some(&mut routes))?;
    route_records::project(setup, &cfg, &frames)
}

#[cfg(test)]
mod tests {
    use super::*;

    const CASE: &[u8] =
        include_bytes!("../../../../prototypes/milestones/fixtures/v1/diversion.json");

    #[test]
    fn one_to_many_is_explicit_and_closures_do_not_mutate_the_graph() -> Result<(), String> {
        let graph = junction(&CONNECTIONS)?;
        let prefix = [ENTRY, JUNCTION];
        let direct = Some(vec![ENTRY, JUNCTION, FREEWAY, RECEIVING]);
        let detour = Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING]);
        assert_eq!(graph.neighbors(node(&graph, JUNCTION)?).count(), 2);
        assert_eq!(
            graph
                .neighbors_directed(node(&graph, RECEIVING)?, petgraph::Incoming)
                .count(),
            2
        );
        assert_eq!(plan(&graph, &prefix, &Restrictions::default())?, direct);
        assert_eq!(
            plan(&graph, &prefix, &Restrictions::close(&graph, &[FREEWAY])?)?,
            detour
        );
        assert_eq!(
            plan(&graph, &prefix, &Restrictions::close(&graph, &[SURFACE])?)?,
            direct
        );
        for lanes in [&[SURFACE, FREEWAY][..], &[ENTRY], &[JUNCTION]] {
            assert_eq!(
                plan(&graph, &prefix, &Restrictions::close(&graph, lanes)?)?,
                None
            );
        }
        assert_eq!(plan(&graph, &prefix, &Restrictions::default())?, direct);
        assert!(Restrictions::close(&graph, &[]).is_err());
        assert!(Restrictions::close(&graph, &[("surface", 0)]).is_err());
        let shared = Restrictions::close(&graph, &[RECEIVING])?;
        assert_eq!(plan(&graph, &[ENTRY, JUNCTION], &shared)?, None);
        assert!(shared.blocks(FREEWAY, RECEIVING) && shared.blocks(SURFACE, RECEIVING));
        let blocked = Restrictions::close(&graph, &[FREEWAY])?;
        assert!(blocked.blocks(JUNCTION, FREEWAY));
        assert!(blocked.blocks(FREEWAY, RECEIVING));
        assert!(!blocked.blocks(JUNCTION, SURFACE));
        assert!(!blocked.blocks(SURFACE, RECEIVING));
        assert_eq!(plan(&graph, &[FREEWAY], &blocked)?, None);
        assert_eq!(
            plan(&graph, &[SURFACE], &blocked)?,
            Some(vec![SURFACE, RECEIVING])
        );
        Ok(())
    }

    #[test]
    fn connectors_select_individual_lanes_and_only_authorized_turns() -> Result<(), String> {
        let mut listed = CONNECTIONS.to_vec();
        listed.retain(|&edge| edge != (JUNCTION, FREEWAY));
        let g = junction(&listed)?;
        assert_eq!(
            plan(&g, &[ENTRY, JUNCTION], &Restrictions::default())?,
            Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING])
        );
        assert!(plan(&g, &[ENTRY, JUNCTION, FREEWAY], &Restrictions::default()).is_err());
        listed.retain(|&edge| edge != (JUNCTION, SURFACE));
        assert!(junction(&listed).is_err());
        for invalid in [
            (ENTRY, JUNCTION),
            (JUNCTION, RECEIVING),
            (JUNCTION, ("surface", 3)),
        ] {
            let mut pairs = CONNECTIONS.to_vec();
            pairs.push(invalid);
            assert!(junction(&pairs).is_err());
        }
        // An adjacent parallel lane with the same endpoints never gains
        // access merely because its physical road meets this intersection.
        let mut parallel = junction(&CONNECTIONS)?;
        let mut road = parallel[node(&parallel, FREEWAY)?];
        road.lane = ("freeway", 2);
        let second = parallel.add_node(road);
        let origin = node(&parallel, JUNCTION)?;
        let exit = node(&parallel, RECEIVING)?;
        parallel.add_edge(second, exit, ());
        let no_first = Restrictions::close(&parallel, &[FREEWAY])?;
        assert_eq!(
            plan(&parallel, &[ENTRY, JUNCTION], &no_first)?,
            Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING])
        );
        parallel.add_edge(origin, second, ());
        assert_eq!(
            plan(&parallel, &[ENTRY, JUNCTION], &no_first)?,
            Some(vec![ENTRY, JUNCTION, road.lane, RECEIVING])
        );
        let both = Restrictions::close(&parallel, &[FREEWAY, road.lane])?;
        assert_eq!(
            plan(&parallel, &[ENTRY, JUNCTION], &both)?,
            Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING])
        );
        Ok(())
    }

    #[test]
    fn ties_use_path_names_and_restrictions_remember_the_approach() -> Result<(), String> {
        let mut order = CONNECTIONS;
        for _ in 0..2 {
            let mut graph = junction(&order)?;
            let surface = node(&graph, SURFACE)?;
            graph[surface].ticks = 7;
            // A turn-only ban must still work independently of a whole-lane closure.
            let blocked = Restrictions {
                lanes: vec![],
                turns: vec![[ENTRY, JUNCTION, FREEWAY]],
            };
            assert_eq!(
                plan(&graph, &[ENTRY, JUNCTION], &Restrictions::default())?,
                Some(vec![ENTRY, JUNCTION, FREEWAY, RECEIVING])
            );
            assert_eq!(
                plan(&graph, &[ENTRY, JUNCTION], &blocked)?,
                Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING])
            );
            assert_eq!(
                plan(&graph, &[ENTRY, JUNCTION, FREEWAY], &blocked)?,
                Some(vec![ENTRY, JUNCTION, FREEWAY, RECEIVING])
            );
            assert_eq!(
                plan(&graph, &[JUNCTION], &blocked)?,
                Some(vec![JUNCTION, FREEWAY, RECEIVING])
            );
            graph[surface].ticks = 6;
            assert_eq!(
                plan(&graph, &[ENTRY, JUNCTION], &Restrictions::default())?,
                Some(vec![ENTRY, JUNCTION, SURFACE, RECEIVING])
            );
            order.reverse();
        }
        Ok(())
    }

    #[test]
    fn report_timing_changes_the_plan_only_after_activation() -> Result<(), String> {
        let early = diversion(CASE, "detour")?;
        let mut doc = input::parse(CASE)?;
        doc["body"]["inputs"]["commands"][3]["after_tick"] = json!(32);
        let late = diversion(
            &serde_json::to_vec(&doc).map_err(|e| e.to_string())?,
            "detour",
        )?;
        let first = early
            .iter()
            .zip(&late)
            .position(|(a, b)| a["state"] != b["state"]);
        assert_eq!(first, Some(120));
        assert_eq!(early[120]["state"]["sample"]["city_tick"], 29);
        for (run, step) in [(&early, 156), (&late, 168)] {
            assert_eq!(run[step - 1]["state"]["sample"]["route"], "freeway");
            let choice = &run[step]["state"]["sample"];
            assert_eq!(choice["route"], "surface");
            assert_eq!(choice["history"], json!(["us101", "junction"]));
            assert_eq!(choice["vehicles"][1]["lanes"], json!([1, 2]));
            assert_eq!(run[519]["state"]["sample"]["counts"]["queued"], 2);
            assert_eq!(run[572]["state"]["sample"]["counts"]["completed"], 2);
        }
        Ok(())
    }

    #[test]
    fn no_route_is_a_terminal_outcome_not_a_gate_wait() -> Result<(), String> {
        let run = diversion(CASE, "isolated")?;
        let counts = &run[519]["state"]["sample"]["counts"];
        assert_eq!(counts["queued"], 1);
        assert_eq!(counts["unfinished"], 1);
        assert_eq!(counts["unserved"], 1);
        let ledger = &run[562]["state"]["sample"]["outcomes"];
        assert_eq!(ledger[0]["status"], "completed");
        assert_eq!(ledger[1]["status"], "unserved");
        assert_eq!(ledger[1]["history"], json!(["us101", "junction"]));
        assert!(ledger[1]["travel"].is_null());
        Ok(())
    }
}
