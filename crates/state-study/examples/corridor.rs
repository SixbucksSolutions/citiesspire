//! ADR0006 recheck. Play back actual #0091 lifecycle and claims, with
//! the same per-step ordered lane index on compact rows and bulk hecs.
//! This measures storage work in isolation, without physics or parallelism.
#![forbid(unsafe_code)]

use citiesspire_id::{Id, Kind, VehicleId};
use serde::Deserialize;
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};
use std::hint::black_box;
use std::time::Instant;

#[derive(Deserialize)]
struct Turn {
    tick: usize,
    state: State,
}
#[derive(Deserialize)]
struct State {
    sample: Sample,
}
#[derive(Deserialize)]
struct Sample {
    vehicles: Vec<Vehicle>,
}
#[derive(Deserialize)]
struct Vehicle {
    slot: usize,
    id: VehicleId,
    x: f64,
    held: Vec<Section>,
}

enum Lane {}
impl Kind for Lane {
    const PREFIX: &'static str = "lane";
}
enum RoadSegment {}
impl Kind for RoadSegment {
    const PREFIX: &'static str = "road_segment";
}
/// A recording lists single lanes and whole ramps together.
#[derive(Clone, Copy, Deserialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(untagged)]
enum Section {
    Lane(Id<Lane>),
    Ramp(Id<RoadSegment>),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Motion {
    front: u64,
    mask: u128,
}
struct Step {
    updates: Vec<Option<Motion>>,
    add: Vec<usize>,
    remove: Vec<usize>,
}

fn read(input: &str) -> Result<Vec<Step>, String> {
    let mut ids = BTreeMap::new();
    let mut lanes = BTreeMap::new();
    let mut active = BTreeSet::new();
    let mut steps = Vec::new();
    for (n, line) in input.lines().enumerate() {
        let turn: Turn = serde_json::from_str(line).map_err(|e| e.to_string())?;
        if turn.tick != n {
            return Err("Non-contiguous recording".into());
        }
        let mut updates = vec![None; 256];
        let mut now = BTreeSet::new();
        for v in turn.state.sample.vehicles {
            if v.slot >= 256
                || !now.insert(v.slot)
                || !v.x.is_finite()
                || v.x.is_sign_negative()
                || v.held.is_empty()
            {
                return Err("Expected a unique live slot, front and held lanes".into());
            }
            if !active.contains(&v.slot)
                && (ids.contains_key(&v.slot) || ids.values().any(|&id| id == v.id))
            {
                return Err("Reused identity".into());
            }
            if *ids.entry(v.slot).or_insert(v.id) != v.id {
                return Err("ID changed".into());
            }
            let mut mask = 0;
            for lane in v.held {
                let next = lanes.len();
                let bit = *lanes.entry(lane).or_insert(next);
                if bit >= 128 || mask & (1_u128 << bit) != 0 {
                    return Err("Invalid claim".into());
                }
                mask |= 1_u128 << bit;
            }
            // Finite, nonnegative f64 positions have the same unsigned bit ordering.
            updates[v.slot] = Some(Motion {
                front: v.x.to_bits(),
                mask,
            });
        }
        steps.push(Step {
            updates,
            add: now.difference(&active).copied().collect(),
            remove: active.difference(&now).copied().collect(),
        });
        active = now;
    }
    if !active.is_empty() || ids.is_empty() {
        return Err("Recording must drain".into());
    }
    Ok(steps)
}

// Same slot map, admissions and removals. Include the bulk write and
// index rebuild for both layouts. Normalize iteration order at the index.
trait Store: Default {
    fn update(&mut self, step: &Step, visit: impl FnMut(usize, Motion)) -> Result<(), String>;
}

#[derive(Default)]
struct Plain {
    rows: Vec<(usize, Motion)>,
    indices: BTreeMap<usize, usize>,
}
impl Store for Plain {
    fn update(&mut self, step: &Step, mut visit: impl FnMut(usize, Motion)) -> Result<(), String> {
        for slot in &step.remove {
            let index = self.indices.remove(slot).ok_or("Missing slot")?;
            self.rows.swap_remove(index);
            if let Some((moved, _)) = self.rows.get(index) {
                self.indices.insert(*moved, index);
            }
        }
        for &slot in &step.add {
            self.indices.insert(slot, self.rows.len());
            self.rows
                .push((slot, step.updates[slot].ok_or("Missing admission")?));
        }
        for (slot, m) in &mut self.rows {
            *m = step.updates[*slot].ok_or("Stale row")?;
            visit(*slot, *m);
        }
        Ok(())
    }
}

#[derive(Default)]
struct Bulk {
    world: hecs::World,
    indices: BTreeMap<usize, hecs::Entity>,
    query: hecs::PreparedQuery<(&'static usize, &'static mut Motion)>,
}
impl Store for Bulk {
    fn update(&mut self, step: &Step, mut visit: impl FnMut(usize, Motion)) -> Result<(), String> {
        for slot in &step.remove {
            let id = self.indices.remove(slot).ok_or("Missing slot")?;
            self.world.despawn(id).map_err(|e| e.to_string())?;
        }
        for &slot in &step.add {
            let id = self
                .world
                .spawn((slot, step.updates[slot].ok_or("Missing admission")?));
            self.indices.insert(slot, id);
        }
        for (&slot, m) in self.query.query_mut(&mut self.world) {
            *m = step.updates[slot].ok_or("Stale component")?;
            visit(slot, *m);
        }
        Ok(())
    }
}

#[derive(Default, Debug, PartialEq, Eq)]
struct Index {
    // (section, front, slot)
    claims: Vec<(u32, u64, usize)>,
    leaders: BTreeMap<usize, (u64, usize)>,
    pairs: usize,
}
impl Index {
    fn advance(&mut self, store: &mut impl Store, step: &Step) -> Result<(), String> {
        self.claims.clear();
        self.leaders.clear();
        self.pairs = 0;
        store.update(step, |slot, m| {
            let mut mask = m.mask;
            while mask != 0 {
                self.claims.push((mask.trailing_zeros(), m.front, slot));
                mask &= mask - 1;
            }
        })?;
        self.claims.sort_unstable();
        for pair in self.claims.windows(2) {
            let (lane, _, slot) = pair[0];
            let (next, front, leader) = pair[1];
            if lane == next {
                self.pairs += 1;
                let candidate = (front, leader);
                let best = self.leaders.entry(slot).or_insert(candidate);
                *best = (*best).min(candidate);
            }
        }
        Ok(())
    }
}

fn verify(steps: &[Step]) -> Result<(usize, usize), String> {
    let (mut plain, mut bulk) = (Plain::default(), Bulk::default());
    let (mut left, mut right) = (Index::default(), Index::default());
    let (mut claims, mut pairs) = (0, 0);
    for (n, step) in steps.iter().enumerate() {
        left.advance(&mut plain, step)?;
        right.advance(&mut bulk, step)?;
        // Compare stored components too, outside the timed runs.
        let rows: BTreeMap<_, _> = plain.rows.iter().copied().collect();
        let ecs: BTreeMap<_, _> = bulk
            .world
            .query_mut::<(&usize, &Motion)>()
            .into_iter()
            .map(|(&k, &m)| (k, m))
            .collect();
        let expected: BTreeMap<_, _> = step
            .updates
            .iter()
            .enumerate()
            .filter_map(|(k, m)| m.map(|value| (k, value)))
            .collect();
        if rows != expected || ecs != expected || left != right {
            return Err(format!("Lane or leader mismatch at {n}"));
        }
        claims += left.claims.len();
        pairs += left.pairs;
    }
    Ok((claims, pairs))
}

fn time<S: Store>(steps: &[Step], indexed: bool) -> Result<u128, String> {
    let started = Instant::now();
    let mut store = S::default();
    let mut index = Index::default();
    for step in steps {
        if indexed {
            index.advance(&mut store, step)?;
        } else {
            store.update(step, |_, _| {})?;
        }
        black_box((&store, &index));
    }
    Ok(started.elapsed().as_nanos())
}

fn main() -> Result<(), String> {
    let file = std::env::args_os()
        .nth(1)
        .ok_or("Expected native corridor JSONL")?;
    let steps = read(&std::fs::read_to_string(file).map_err(|e| e.to_string())?)?;
    let (claims, pairs) = verify(&steps)?;
    let changes: usize = steps
        .windows(2)
        .map(|pair| {
            pair[0]
                .updates
                .iter()
                .zip(&pair[1].updates)
                .filter(|(a, b)| matches!((a,b),(Some(left),Some(right)) if left.mask!=right.mask))
                .count()
        })
        .sum();
    let measure = |indexed| -> Result<(u128, u128), String> {
        let mut plain = [0; 11];
        let mut bulk = [0; 11];
        for i in 0..11 {
            if i % 2 == 0 {
                plain[i] = time::<Plain>(&steps, indexed)?;
                bulk[i] = time::<Bulk>(&steps, indexed)?;
            } else {
                bulk[i] = time::<Bulk>(&steps, indexed)?;
                plain[i] = time::<Plain>(&steps, indexed)?;
            }
        }
        plain.sort_unstable();
        bulk.sort_unstable();
        Ok((plain[5], bulk[5]))
    };
    let (base_plain, base_bulk) = measure(false)?;
    let (plain, bulk) = measure(true)?;
    println!(
        "{}",
        json!({"matched":steps.len(),"admissions":steps.iter().map(|s|s.add.len()).sum::<usize>(),
        "exits":steps.iter().map(|s|s.remove.len()).sum::<usize>(),"claims":claims,"adjacent_pairs":pairs,
        "membership_changes":changes,"plain_storage_ns":base_plain,"hecs_storage_ns":base_bulk,
        "plain_median_ns":plain,"bulk_hecs_median_ns":bulk,"repeats":11})
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn claim_then_release_and_drain() -> Result<(), String> {
        let [first, second] = ["2", "1"].map(|slot| VehicleId::named("test", slot));
        let [a, b] = ["a", "b"].map(|name| Id::<Lane>::named("test", name));
        let c = Id::<RoadSegment>::named("test", "c");
        let row = |tick: usize, vehicles| {
            json!({"tick":tick,"state":{"sample":{"vehicles":vehicles}}}).to_string()
        };
        let mut lines = [
            row(
                0,
                json!([{"slot":2,"id":first,"x":0.0,"held":[a,b]},
                    {"slot":1,"id":second,"x":5.0,"held":[b]}]),
            ),
            row(1, json!([{"slot":1,"id":second,"x":6.0,"held":[c]}])),
            row(2, json!([])),
        ];
        assert_eq!(verify(&read(&lines.join("\n"))?)?, (4, 1));
        lines[1] = row(1, json!([{"slot":1,"id":second,"x":6.0,"held":[c,c]}]));
        assert!(read(&lines.join("\n")).is_err());
        Ok(())
    }
}
