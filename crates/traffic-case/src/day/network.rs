//! Synthetic slot-routes-v1 on the estimated #0070 graph. The corridor loader
//! checks the graph and enumerates unique paths in source, then sink order.
//! Keep that order within each side. Neither the turns nor these distances
//! are measured travel patterns. See docs/corridor-coverage.md and CREDITS.md.
use crate::{
    identity::{self, SectionId},
    merge::corridor::workday_layout,
};
use std::{cmp::Reverse, collections::BTreeMap};

#[derive(Clone, Debug)]
pub(super) struct Link {
    pub key: String,
    pub id: SectionId,
    pub length: i32,
}

#[derive(Clone, Debug, Default)]
struct Choices {
    shore: Vec<usize>,
    entry: Vec<usize>,
    exit: Vec<usize>,
}

#[derive(Clone, Debug)]
pub(crate) struct Network {
    pub(super) links: Vec<Link>,
    pub(super) paths: Vec<Vec<usize>>,
    pub(super) order: Vec<usize>,
    lanes: Vec<u8>,
    choices: [Choices; 5],
}

// Travel stage and millimetres. Keep #0079's 180 s at 1,429 mm/step on
// each shore. Split the east receiving distance equally over three links.
// Scale the 380:140:380 deck to 7.2 km and assume 70 units per island stub.
fn geometry(key: &str) -> Result<(u8, i32), String> {
    const SHORE: i32 = 180 * 12 * 1_429;
    match key.split('.').collect::<Vec<_>>().as_slice() {
        ["west", "meter", _] | ["east", "sf", "approach" | "ramp", _] => Ok((0, SHORE)),
        [_, "ybi", "entry"] => Ok((0, 560_000)),
        [_, "deck", _, "part", "1"] => Ok((1, 3_040_000)),
        [_, "deck", _, "part", "2"] => Ok((2, 1_120_000)),
        [_, "deck", _, "part", "3"] => Ok((3, 3_040_000)),
        ["east", "gain", _] => Ok((4, SHORE / 3)),
        ["east", "split", _] => Ok((5, SHORE / 3)),
        ["east", "oakland", "receiving" | "ramp", _] | ["east", "branch", _] => Ok((6, SHORE / 3)),
        ["west", "sf", "receiving" | "ramp", _] => Ok((6, SHORE)),
        [_, "ybi", "exit"] => Ok((6, 560_000)),
        _ => Err(format!("Unknown workday section {key}")),
    }
}

impl Network {
    pub(super) fn new(west: bool) -> Result<Self, String> {
        let layout = workday_layout()?;
        let side = if west { "west." } else { "east." };
        let inventory = layout["links"].as_object().ok_or("Missing links")?;
        let mut index = BTreeMap::new();
        let mut links = Vec::new();
        let mut stages = Vec::new();
        for (key, link) in inventory.iter().filter(|(k, _)| k.starts_with(side)) {
            let (stage, length) = geometry(key)?;
            index.insert(key.as_str(), links.len());
            stages.push(stage);
            links.push(Link {
                key: key.clone(),
                id: identity::read(&link["id"])?,
                length,
            });
        }
        // A strict increase on every edge proves this is a downstream-first
        // order. Resolve unrelated links by name, independently of graph walks.
        let mut order = (0..links.len()).collect::<Vec<_>>();
        order.sort_unstable_by_key(|&i| (Reverse(stages[i]), &links[i].key));
        let mut net = Self {
            links,
            paths: Vec::new(),
            order,
            lanes: Vec::new(),
            choices: Default::default(),
        };
        for row in layout["paths"].as_array().ok_or("Missing gateway paths")? {
            if !row[0].as_str().is_some_and(|k| k.starts_with(side)) {
                continue;
            }
            let path = row
                .as_array()
                .ok_or("Invalid gateway path")?
                .iter()
                .map(|k| {
                    k.as_str()
                        .and_then(|k| index.get(k))
                        .copied()
                        .ok_or("Unmapped route link")
                })
                .collect::<Result<Vec<_>, _>>()?;
            if path.windows(2).any(|p| stages[p[0]] >= stages[p[1]]) {
                return Err("Workday path would reverse travel order".into());
            }
            net.add_path(path)?;
        }
        if net.choices.iter().any(|c| c.shore.is_empty()) {
            return Err("Unserved workday deck lane".into());
        }
        Ok(net)
    }

    fn add_path(&mut self, path: Vec<usize>) -> Result<(), String> {
        // Every source feeds the first or third part of exactly one deck lane.
        let deck = &self.links[*path.get(1).ok_or("Short gateway path")?].key;
        let lane = deck
            .split_once(".deck.D")
            .and_then(|(_, tail)| tail.split_once('.'))
            .and_then(|(n, _)| n.parse::<u8>().ok())
            .filter(|n| (1..=5).contains(n))
            .ok_or("Gateway does not feed a deck lane")?;
        let choices = &mut self.choices[usize::from(lane - 1)];
        let route = self.paths.len();
        let source = &self.links[path[0]].key;
        let sink = &self.links[*path.last().ok_or("Missing sink")?].key;
        if source.ends_with(".ybi.entry") {
            choices.entry.push(route);
        } else if sink.ends_with(".ybi.exit") {
            choices.exit.push(route);
        } else if source == "east.sf.approach.3" {
            // Three mainline slots per Essex slot in the E3 rotation.
            choices.shore.extend([route; 3]);
        } else {
            choices.shore.push(route);
        }
        self.paths.push(path);
        self.lanes.push(lane);
        Ok(())
    }

    /// Cycle within each nominal lane using the original directional slot.
    /// On W1 and E5 reserve one in twenty lane slots each for island exits
    /// and entries (1% each of directional demand). The three-way branches
    /// rotate independently because 3 and 20 are coprime.
    pub(super) fn route(&self, slot: u32) -> usize {
        let slot = slot as usize;
        let choices = &self.choices[slot % 5];
        let k = slot / 5;
        let group = match k % 20 {
            0 if !choices.exit.is_empty() => &choices.exit,
            1 if !choices.entry.is_empty() => &choices.entry,
            _ => &choices.shore,
        };
        group[k % group.len()]
    }

    pub(super) fn lane(&self, route: usize) -> u8 {
        self.lanes[route]
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn both_sides_cover_the_exact_inventory_downstream_first() -> Result<(), String> {
        let layout = workday_layout()?;
        let mut moves = BTreeSet::new();
        let mut ids = BTreeSet::new();
        for west in [true, false] {
            let net = Network::new(west)?;
            assert_eq!(net.paths.len(), if west { 24 } else { 13 });
            assert_eq!(net.order.len(), net.links.len());
            let mut rank = vec![0; net.links.len()];
            for (n, &i) in net.order.iter().enumerate() {
                let link = &net.links[i];
                assert!(ids.insert(link.id));
                assert_eq!(layout["links"][&link.key]["id"], link.id.to_string());
                rank[i] = n;
            }
            for path in &net.paths {
                for pair in path.windows(2) {
                    let (a, b) = (pair[0], pair[1]);
                    assert!(rank[b] < rank[a]);
                    moves.insert((net.links[a].key.clone(), net.links[b].key.clone()));
                }
                let island = path.iter().any(|&i| net.links[i].key.contains(".ybi."));
                let length: i32 = path.iter().map(|&i| net.links[i].length).sum();
                assert_eq!(length, if island { 6_686_640 } else { 13_373_280 });
            }
        }
        assert_eq!(ids.len(), 86);
        for pair in layout["moves"].as_array().ok_or("Missing moves")? {
            assert!(moves.remove(&(
                pair[0].as_str().ok_or("Missing origin")?.to_owned(),
                pair[1].as_str().ok_or("Missing target")?.to_owned(),
            )));
        }
        assert!(moves.is_empty());
        Ok(())
    }

    #[test]
    fn every_rotation_exercises_all_legal_paths() -> Result<(), String> {
        // Five lanes times the least common multiple of 3, 4, 8 and 20.
        for west in [true, false] {
            let net = Network::new(west)?;
            let mut totals = vec![0; net.paths.len()];
            let (mut entries, mut exits, mut essex) = (0, 0, 0);
            for slot in 0..600 {
                let route = net.route(slot);
                assert_eq!(route, net.route(slot + 600));
                assert_eq!(u32::from(net.lane(route)), 1 + slot % 5);
                totals[route] += 1;
                let path = &net.paths[route];
                let source = &net.links[path[0]].key;
                let sink = &net.links[*path.last().ok_or("Missing destination")?].key;
                entries += usize::from(source.ends_with(".ybi.entry"));
                exits += usize::from(sink.ends_with(".ybi.exit"));
                essex += usize::from(source == "east.sf.ramp.1");
            }
            assert!(totals.iter().all(|&n| n > 0));
            assert_eq!((entries, exits, essex), (6, 6, if west { 0 } else { 30 }));
        }
        Ok(())
    }
}
