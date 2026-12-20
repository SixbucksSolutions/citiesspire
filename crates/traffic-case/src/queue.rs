//! Native execution of the guided bridge queue, using the frozen v1 input contract.

use std::collections::BTreeMap;

const US101: usize = 0;
const I280: usize = 1;
const SURFACE: usize = 2;
const FREEWAY: usize = 3;
const BRIDGE: usize = 4;
const ROADS: [&str; 5] = ["us101", "i280", "surface", "freeway", "bridge"];
const STEPS: usize = 12;

#[derive(Clone, Copy, Debug)]
struct Profile {
    length: i32,
    top_speed: i32,
    acceleration: i32,
    braking: i32,
}

struct Trip {
    slot: usize,
    id: String,
    kind: String,
    origin: usize,
    created_tick: usize,
    profile: Profile,
}

struct Config {
    trips: Vec<Trip>,
    lengths: [i32; 5],
    paths: [Vec<[i32; 2]>; 5],
    surface_limit: i32,
    gap: i32,
    stop_line: i32,
    surface_capacity: usize,
    freeway_capacity: usize,
}

#[derive(Clone, Copy, Debug)]
struct Body {
    trip: usize,
    front: i32,
    speed: i32,
    entering_from: Option<usize>,
}

struct Sample {
    bodies: BTreeMap<usize, (usize, Body)>,
    outside: usize,
    departures: Vec<usize>,
}

impl Sample {
    fn queued(&self) -> usize {
        self.outside + self.bodies.values().filter(|(_, b)| b.speed == 0).count()
    }
}

mod metrics;
mod motion;
mod records;

use crate::{identity, input};
use serde_json::{Value, json};
use std::collections::BTreeSet;

fn amount(data: &Value, field: &str) -> Result<usize, String> {
    data[field]
        .as_u64()
        .and_then(|n| usize::try_from(n).ok())
        .ok_or_else(|| format!("Expected count for {field}"))
}

fn distance(data: &Value, field: &str) -> Result<i32, String> {
    data[field]
        .as_i64()
        .and_then(|n| i32::try_from(n).ok())
        .ok_or_else(|| format!("Expected integer for {field}"))
}

impl Config {
    // The pinned v1 schema fixes the two connected gateways and oldest-first rule.
    fn load(body: &Value) -> Result<Self, String> {
        let inputs = &body["inputs"];
        let mut trips = Vec::new();
        for request in inputs["requests"]
            .as_array()
            .ok_or("Missing queue demand")?
        {
            let kind = request["kind"].as_str().ok_or("Missing vehicle kind")?;
            let profile = &inputs["profiles"][kind];
            let origin = match request["origin"].as_str() {
                Some("us101") => US101,
                Some("i280") => I280,
                _ => return Err("Unknown origin".into()),
            };
            trips.push(Trip {
                id: request["id"]
                    .as_str()
                    .ok_or("Missing vehicle ID")?
                    .to_owned(),
                slot: amount(request, "slot")?,
                origin,
                kind: kind.to_owned(),
                created_tick: amount(request, "created_tick")?,
                profile: Profile {
                    length: distance(profile, "length")?,
                    top_speed: distance(profile, "top_speed")?,
                    acceleration: distance(profile, "acceleration")?,
                    braking: distance(profile, "braking")?,
                },
            });
        }
        let mut lengths = [0; 5];
        let mut paths: [Vec<[i32; 2]>; 5] = Default::default();
        for (i, name) in ROADS.iter().enumerate() {
            let road = &body["paths"][*name];
            lengths[i] = distance(road, "length")?;
            paths[i] = serde_json::from_value(road["points"].clone()).map_err(|e| e.to_string())?;
        }
        Ok(Self {
            trips,
            lengths,
            paths,
            surface_limit: distance(inputs, "surface_speed_limit")?,
            gap: distance(inputs, "gap")?,
            stop_line: distance(inputs, "stop_line")?,
            surface_capacity: amount(inputs, "surface_capacity")?,
            freeway_capacity: amount(inputs, "freeway_capacity")?,
        })
    }

    fn by_kind(&self, indices: &[usize]) -> Value {
        let cars = indices
            .iter()
            .filter(|&&i| self.trips[i].kind == "car")
            .count();
        json!({"car":cars,"truck":indices.len()-cars})
    }
}

#[derive(Default)]
struct Network {
    built: BTreeMap<String, String>,
    links: Vec<[String; 3]>,
    segments: BTreeMap<[String; 3], Value>,
    earned: BTreeSet<&'static str>,
}

impl Network {
    fn apply(&mut self, command: &Value, seed: i64) -> Result<(), String> {
        let name = command["build"].as_str().ok_or("Missing build action")?;
        let road_id = identity::entity_id(seed, "peninsula", "road", &command["build"])?;
        self.built.insert(name.to_owned(), road_id);
        for edge in command["directed_edges"]
            .as_array()
            .ok_or("Missing build edges")?
        {
            let link: [String; 3] =
                serde_json::from_value(edge.clone()).map_err(|e| e.to_string())?;
            if !self.segments.contains_key(&link) {
                let id = identity::entity_id(seed, "peninsula", "segment", edge)?;
                self.links.push(link.clone());
                self.segments.insert(
                    link,
                    json!({"link":edge,"type":"segment","id":id,
                    "created_tick":command["after_tick"],"created_substep":0}),
                );
            }
        }
        Ok(())
    }

    fn freeway(&self) -> bool {
        self.built.contains_key("freeway")
    }

    // These are the three reachable road rules in stock.toml for the fixed
    // guided build. The US-101 approach and I-280 ramp connect at tick zero.
    fn sweep(&mut self, tick: usize) -> Vec<&'static str> {
        if !tick.is_multiple_of(5) {
            return Vec::new();
        }
        let mut due = Vec::new();
        for (id, ready) in [
            (
                "city.crossroads",
                self.freeway() && self.built.contains_key("ramp"),
            ),
            ("city.full-throttle", self.built.contains_key("ramp")),
            (
                "city.regional-connector",
                self.built.contains_key("surface"),
            ),
        ] {
            if ready && self.earned.insert(id) {
                due.push(id);
            }
        }
        due
    }
}

/// One instance owns a single validated case. The default horizon is the
/// original reference. Draining is opt-in and injects no new requests.
pub struct Queue {
    seed: i64,
    cfg: Config,
    commands: Vec<Value>,
    horizon: usize,
    tick: usize,
    issued: usize,
    waiting: Vec<usize>,
    completed: Vec<usize>,
    peak: usize,
    network: Network,
    flow: motion::Motion,
    geometry: records::Geometry,
    stats: metrics::Stats,
    frames: Vec<Sample>,
}

impl Queue {
    pub fn load(bytes: &[u8]) -> Result<Self, String> {
        let mut doc = input::parse(bytes)?;
        input::validate(&doc)?;
        if doc["case"] != "queue" {
            return Err("Expected the portable queue case".into());
        }
        identity::regenerate(&mut doc)?;
        let inputs = &doc["body"]["inputs"];
        let cfg = Config::load(&doc["body"])?;
        Ok(Self {
            seed: doc["seed"].as_i64().ok_or("Missing seed")?,
            commands: inputs["commands"]
                .as_array()
                .ok_or("Missing commands")?
                .clone(),
            horizon: amount(inputs, "ticks")?,
            geometry: records::Geometry::new(&cfg),
            cfg,
            tick: 0,
            issued: 0,
            waiting: Vec::new(),
            completed: Vec::new(),
            peak: 0,
            network: Network::default(),
            flow: motion::Motion::default(),
            stats: metrics::Stats::default(),
            frames: Vec::new(),
        })
    }

    /// Advance exactly one 12-substep turn. None means the requested horizon
    /// was reached, or the last departure was already committed during drain.
    pub fn advance(&mut self, drain: bool) -> Result<Option<Value>, String> {
        if self.tick >= self.horizon && (!drain || self.waiting.is_empty()) {
            return Ok(None);
        }
        if self.tick >= self.horizon + 2 * self.cfg.trips.len() {
            return Err("Queue failed to clear within the bounded drain".into());
        }
        for command in &self.commands {
            if command["after_tick"] == self.tick {
                self.network.apply(command, self.seed)?;
            }
        }
        self.tick += 1;
        let tick = self.tick;
        let freeway = self.network.freeway();
        let mut arrivals = Vec::new();
        while let Some(trip) = self
            .cfg
            .trips
            .get(self.issued)
            .filter(|t| t.created_tick == tick)
        {
            arrivals.push(json!({
                "slot": trip.slot, "id": trip.id, "kind": trip.kind,
                "origin": ROADS[trip.origin], "created_tick": tick, "created_substep": 0
            }));
            self.waiting.push(self.issued);
            self.issued += 1;
        }
        self.frames = self.flow.advance(&self.cfg, &self.waiting, freeway);
        let end = &self.frames[STEPS];
        self.waiting.retain(|id| !end.departures.contains(id));
        self.completed.extend(&end.departures);
        let capacity = if freeway {
            self.cfg.freeway_capacity
        } else {
            self.cfg.surface_capacity
        };
        if self.issued != self.waiting.len() + self.completed.len()
            || self.waiting.len() != end.bodies.len() + end.outside
            || end.departures.len() > capacity
        {
            return Err(format!("Queue accounting failure at tick {tick}"));
        }
        let peak = self.frames.iter().map(Sample::queued).max().unwrap_or(0);
        self.peak = self.peak.max(peak);
        let (vehicles, exits) = self.geometry.rows(&self.cfg, &self.waiting, &self.frames);
        let road_stats = self.stats.record(tick, &self.frames);
        let awards = self.network.sweep(tick);
        let mut row = json!({
            "schema": "citiesspire.turn.v2", "seed": self.seed, "scenario": "peninsula",
            "event": "tick_snapshot", "tick": tick, "substep": STEPS, "case": {},
            "road_ids": self.network.built,
            "segments": self.network.segments.values().collect::<Vec<_>>(),
            "state": {
                "arrivals": arrivals, "vehicles": vehicles, "exits": exits,
                "road_stats": road_stats,
                "built": self.network.built.keys().collect::<Vec<_>>(),
                "ramp": self.network.built.contains_key("ramp"),
                "route": if freeway {"freeway"} else {"surface"},
                "roads": self.network.links,
                "awards": self.network.earned, "new_awards": awards,
                "counters": {
                    "waiting": self.waiting.len(), "onmap": end.bodies.len(),
                    "offmap": end.outside, "queued": end.queued(),
                    "current_tick_peak": peak, "peak_queue": self.peak,
                    "crossed_by_kind": self.cfg.by_kind(&self.completed),
                    "waiting_by_kind": self.cfg.by_kind(&self.waiting)
                }
            }
        });
        if tick == 1 {
            row["setup"] = json!({"scenario":"peninsula"});
        }
        Ok(Some(row))
    }

    /// Optional observation stream for the viewer. The engine never reads it.
    pub fn motion_frames(&self) -> impl Iterator<Item = Value> + '_ {
        self.frames
            .iter()
            .enumerate()
            .skip(1)
            .map(|(substep, sample)| {
                let vehicles: Vec<_> = sample
                    .bodies
                    .iter()
                    .map(|(&trip, (road, body))| {
                        json!({
                            "slot": self.cfg.trips[trip].slot, "road": ROADS[*road],
                            "front": body.front, "speed": body.speed,
                            "entering_from": body.entering_from.map(|r| ROADS[r])
                        })
                    })
                    .collect();
                let prior = self.frames[substep - 1].departures.len();
                let departed: Vec<_> = sample.departures[prior..]
                    .iter()
                    .map(|&i| self.cfg.trips[i].slot)
                    .collect();
                let previous_total = self.completed.len() - self.frames[STEPS].departures.len();
                json!({
                    "tick": self.tick, "substep": substep, "vehicles": vehicles,
                    "departed": departed, "queued": sample.queued(), "offmap": sample.outside,
                    "freeway": self.network.freeway(),
                    "completed": previous_total + sample.departures.len()
                })
            })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn drain_resumes_the_same_queue_without_new_demand() -> Result<(), String> {
        let mut queue = Queue::load(include_bytes!(
            "../../../prototypes/milestones/fixtures/v1/queue.json"
        ))?;
        assert_eq!(queue.motion_frames().count(), 0);
        while let Some(row) = queue.advance(false)? {
            assert_eq!(queue.motion_frames().count(), STEPS);
            assert_eq!(row["tick"], queue.tick);
            assert_eq!(
                row["state"]["route"],
                if queue.tick > 40 {
                    "freeway"
                } else {
                    "surface"
                }
            );
        }
        assert_eq!(queue.tick, 60);
        assert_eq!((queue.completed.len(), queue.waiting.len()), (70, 78));
        while let Some(row) = queue.advance(true)? {
            assert_eq!(row["state"]["arrivals"], json!([]));
        }
        assert_eq!(queue.tick, 100);
        assert!(queue.waiting.is_empty());
        let unique: BTreeSet<_> = queue.completed.iter().copied().collect();
        assert_eq!(unique.len(), 148);
        assert_eq!(unique.len(), queue.completed.len());
        Ok(())
    }
}
