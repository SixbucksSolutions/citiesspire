//! Frozen projection of #0070. See docs/corridor-coverage.md and CREDITS.md.
//! The lanes and permissions are inputs. Derive every gateway path here.
use crate::identity::entity_id;
use petgraph::{
    algo::{all_simple_paths, is_cyclic_directed},
    graph::DiGraph,
};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, hash_map::RandomState};

const INPUT: &str = include_str!("../../../../../prototypes/milestones/fixtures/corridor-v1.json");
const LOWER: &str = "surface.crossing.1";
pub(super) const EAST: [(&str, &str); 3] = [
    ("east.sf.approach.2", "east.oakland.receiving.2"),
    ("east.sf.approach.3", "east.oakland.receiving.3"),
    ("east.sf.ramp.1", "east.oakland.receiving.3"),
];
const WEST: [(&str, &str); 5] = [
    ("west.meter.1", "west.sf.receiving.1"),
    ("west.meter.4", "west.sf.receiving.2"),
    ("west.meter.7", "west.sf.ramp.1"),
    ("west.meter.11", "west.sf.receiving.4"),
    ("west.meter.14", "west.sf.receiving.5"),
];
pub(super) const LOCAL: [(&str, &str); 4] = [
    ("east.sf.approach.1", "east.oakland.receiving.1"),
    ("east.sf.approach.4", "east.oakland.ramp.1"),
    ("east.sf.approach.5", "east.ybi.exit"),
    ("east.ybi.entry", "east.branch.1"),
];

pub(super) struct Network {
    pub layout: Value,
    pub east: Vec<usize>,
    pub west: Vec<usize>,
    pub local: Vec<usize>,
    pub target: u8,
}

fn strings(v: &Value, len: usize) -> Result<Vec<&str>, String> {
    let rows = v
        .as_array()
        .filter(|a| a.len() == len)
        .ok_or("Bad inventory size")?;
    rows.iter()
        .map(|s| s.as_str().ok_or_else(|| "Missing lane key".to_owned()))
        .collect()
}

impl Network {
    pub fn load() -> Result<Self, String> {
        Self::from_layout(serde_json::from_str(INPUT).map_err(|e| e.to_string())?)
    }
    fn from_layout(mut layout: Value) -> Result<Self, String> {
        let world = layout["world"].as_str().ok_or("Missing world")?;
        if layout["estimated"] != true || layout["seed"] != 42 || world != "corridor-coverage-v001"
        {
            return Err("Expected the bounded estimated corridor".into());
        }
        let links = layout["links"].as_object().ok_or("Missing sections")?;
        let mut graph = DiGraph::<&str, ()>::new();
        let mut nodes = BTreeMap::new();
        let mut ids = BTreeSet::new();
        for (key, lane) in links {
            let id = lane["id"].as_str().ok_or("Missing section ID")?;
            if !(id.starts_with("lane_") || id.starts_with("road_segment_"))
                || !ids.insert(id)
                || !lane["length_e7"].as_u64().is_some_and(|v| v > 0)
            {
                return Err("Invalid section identity or length".into());
            }
            nodes.insert(key.as_str(), graph.add_node(key));
        }
        let index = |k: &str| {
            nodes
                .get(k)
                .copied()
                .ok_or_else(|| format!("Unknown lane {k}"))
        };
        let mut moves = Vec::new();
        for pair in layout["moves"].as_array().ok_or("Missing movements")? {
            let keys = strings(pair, 2)?;
            let (a, b) = (keys[0], keys[1]);
            let (u, v) = (index(a)?, index(b)?);
            if a == LOWER
                || b == LOWER
                || a.split('.').next() != b.split('.').next()
                || links[a]["end"] != links[b]["start"]
                || graph.contains_edge(u, v)
            {
                return Err(format!("Illegal or repeated movement {a} to {b}"));
            }
            graph.add_edge(u, v, ());
            moves.push(entity_id(42, world, "movement", pair)?);
        }
        if nodes.len() != 87 || moves.len() != 76 || is_cyclic_directed(&graph) {
            return Err("Incomplete or cyclic network".into());
        }
        let mut paths = Vec::new();
        let mut by_pair = BTreeMap::new();
        let mut used = BTreeSet::new();
        let sources = strings(&layout["sources"], 24)?;
        let sinks = strings(&layout["sinks"], 16)?;
        for a in sources {
            for &b in &sinks {
                let mut paths_here = all_simple_paths::<Vec<_>, _, RandomState>(
                    &graph,
                    index(a)?,
                    index(b)?,
                    0,
                    None,
                );
                if let Some(path) = paths_here.next() {
                    if paths_here.next().is_some() || by_pair.insert((a, b), paths.len()).is_some()
                    {
                        return Err("Ambiguous bounded path".into());
                    }
                    used.extend(path.windows(2).map(|p| (p[0], p[1])));
                    paths.push(
                        path.iter()
                            .map(|&n| graph[n].to_owned())
                            .collect::<Vec<_>>(),
                    );
                }
            }
        }
        if paths.len() != 37 || used.len() != 76 {
            return Err("Gateway paths do not cover the accepted movements".into());
        }
        let select = |pairs: &[(&str, &str)]| -> Result<Vec<usize>, String> {
            pairs
                .iter()
                .map(|p| {
                    by_pair
                        .get(p)
                        .copied()
                        .ok_or_else(|| format!("Unreachable gateway {p:?}"))
                })
                .collect()
        };
        let east = select(&EAST)?;
        let west = select(&WEST)?;
        let local = select(&LOCAL)?;
        // These are separate conflict domains only because they do not
        // share any lane. Refuse to run independently if the inventory changes.
        let mut reserved = BTreeSet::new();
        for routes in [&east[..], &west[..]]
            .into_iter()
            .chain(local.iter().map(std::slice::from_ref))
        {
            let sections: BTreeSet<_> = routes.iter().flat_map(|&n| paths[n].iter()).collect();
            if !reserved.is_disjoint(&sections) {
                return Err("Independent streams would share pavement".into());
            }
            reserved.extend(sections);
        }
        if paths[east[2]][1..] != paths[east[1]][1..]
            || east.iter().any(|&i| paths[i].len() != 7)
            || west.iter().any(|&i| paths[i].len() != 5)
        {
            return Err("Unexpected merge or shore sequence".into());
        }
        // The truck wants Fremont. Its starting lane cannot exit there.
        let target = west
            .iter()
            .position(|&i| paths[i].last().is_some_and(|k| k == "west.sf.ramp.1"))
            .ok_or("No Fremont exit")?;
        let target = u8::try_from(target + 1).map_err(|e| e.to_string())?;
        if target != 3
            || paths[west[2]][2] != "west.deck.D3.part.2"
            || paths[west[3]][2] != "west.deck.D4.part.2"
        {
            return Err("Fremont requires the adjacent lane".into());
        }
        layout["paths"] = json!(paths);
        layout["movements"] = json!(moves);
        Ok(Self {
            layout,
            east,
            west,
            local,
            target,
        })
    }

    pub fn path(&self, index: usize) -> Result<&[Value], String> {
        self.layout["paths"][index]
            .as_array()
            .map(Vec::as_slice)
            .ok_or_else(|| "Missing selected path".into())
    }

    pub fn lengths(&self, index: usize) -> Result<Vec<f64>, String> {
        let mut distance = 0.0;
        self.path(index)?
            .iter()
            .map(|key| {
                let value = self.layout["links"][key.as_str().ok_or("Missing lane")?]["length_e7"]
                    .as_f64()
                    .ok_or("Invalid length")?;
                distance += value / 1e7;
                Ok(distance)
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_missing_duplicate_and_grade_leaks() -> Result<(), String> {
        let mut layout = Network::load()?.layout;
        layout["moves"][0] = layout["moves"][1].clone();
        assert!(Network::from_layout(layout).is_err());
        let mut layout = Network::load()?.layout;
        layout["moves"][0][1] = json!(LOWER);
        assert!(Network::from_layout(layout).is_err());
        let mut layout = Network::load()?.layout;
        layout["moves"].as_array_mut().ok_or("missing")?.pop();
        assert!(Network::from_layout(layout).is_err());
        Ok(())
    }
}
