//! Committed vehicle records and schematic centerline projection.

use serde_json::{Value, json};

use super::{Config, ROADS, Sample, Trip};

struct Path {
    points: Vec<[i32; 2]>,
    lengths: Vec<f64>,
    total: f64,
    logical_length: i32,
}

/// Python 3.15's compensated float sum, preserving its final rounding rule.
fn compensated_sum(values: &[f64]) -> f64 {
    let mut high = 0.0_f64;
    let mut low = 0.0_f64;
    for &value in values {
        let next = high + value;
        low += if high.abs() >= value.abs() {
            (high - next) + value
        } else {
            (value - next) + high
        };
        high = next;
    }
    if low != 0.0 && low.is_finite() {
        high + low
    } else {
        high
    }
}

pub(super) struct Geometry {
    paths: Vec<Path>,
}

impl Geometry {
    pub(super) fn new(cfg: &Config) -> Self {
        let paths = cfg
            .paths
            .iter()
            .zip(cfg.lengths)
            .map(|(points, logical_length)| {
                let lengths: Vec<_> = points
                    .windows(2)
                    .map(|pair| {
                        // Fixture coordinates are small integers: the squared sum is exact.
                        // sqrt therefore has the same correctly rounded result as math.dist.
                        let dx = f64::from(pair[1][0]) - f64::from(pair[0][0]);
                        let dy = f64::from(pair[1][1]) - f64::from(pair[0][1]);
                        (dx * dx + dy * dy).sqrt()
                    })
                    .collect();
                Path {
                    points: points.clone(),
                    total: compensated_sum(&lengths),
                    lengths,
                    logical_length,
                }
            })
            .collect();
        Self { paths }
    }

    pub(super) fn position(
        &self,
        mut road: usize,
        mut distance: i32,
        previous: Option<usize>,
    ) -> [f64; 2] {
        if distance < 0
            && let Some(prior) = previous
        {
            road = prior;
            distance += self.paths[road].logical_length;
        }
        let path = &self.paths[road];
        let progress = f64::from(distance.max(0)) / f64::from(path.logical_length);
        let mut remaining = progress * path.total;
        for (pair, &length) in path.points.windows(2).zip(&path.lengths) {
            if remaining <= length {
                let ratio = remaining / length;
                return [
                    f64::from(pair[0][0]) + (f64::from(pair[1][0]) - f64::from(pair[0][0])) * ratio,
                    f64::from(pair[0][1]) + (f64::from(pair[1][1]) - f64::from(pair[0][1])) * ratio,
                ];
            }
            remaining -= length;
        }
        path.points
            .last()
            .map_or([0.0; 2], |point| point.map(f64::from))
    }

    pub(super) fn rows(
        &self,
        cfg: &Config,
        waiting: &[usize],
        frames: &[Sample],
    ) -> (Vec<Value>, Vec<Value>) {
        let end = frames.last();
        let vehicles = waiting
            .iter()
            .filter(|trip| !end.is_some_and(|sample| sample.departures.contains(trip)))
            .map(|&index| {
                let trip = &cfg.trips[index];
                let mut row = identity(trip);
                if let Some(&(road, body)) = end.and_then(|sample| sample.bodies.get(&index)) {
                    let rear = body.front - trip.profile.length;
                    if let Some(fields) = row.as_object_mut() {
                        fields.extend(
                            json!({
                                "status": "onmap", "road": ROADS[road], "front": body.front,
                                "rear": rear, "speed": body.speed,
                                "entering_from": body.entering_from.map(|prior| ROADS[prior]),
                                "front_xy": self.position(road, body.front, body.entering_from),
                                "rear_xy": self.position(road, rear, body.entering_from),
                            })
                            .as_object()
                            .into_iter()
                            .flat_map(|fields| fields.clone()),
                        )
                    }
                } else {
                    if let Some(fields) = row.as_object_mut() {
                        fields.extend(
                            json!({
                                "status": "offmap", "road": ROADS[trip.origin], "front": null,
                                "rear": null, "speed": 0, "entering_from": null,
                                "front_xy": null, "rear_xy": null,
                            })
                            .as_object()
                            .into_iter()
                            .flat_map(|fields| fields.clone()),
                        )
                    }
                }
                row
            })
            .collect();
        let exits = end
            .into_iter()
            .flat_map(|sample| &sample.departures)
            .filter_map(|&index| {
                let trip = &cfg.trips[index];
                let &(road, body) = frames
                    .iter()
                    .rev()
                    .find_map(|sample| sample.bodies.get(&index))?;
                let front = cfg.lengths[road];
                let rear = front - trip.profile.length;
                let mut row = identity(trip);
                if let Some(fields) = row.as_object_mut() {
                    fields.extend(
                        json!({
                            "status": "exited", "road": ROADS[road], "front": front,
                            "rear": rear, "speed": front - body.front,
                            "entering_from": body.entering_from.map(|prior| ROADS[prior]),
                            "front_xy": self.position(road, front, None),
                            "rear_xy": self.position(road, rear, None),
                        })
                        .as_object()
                        .into_iter()
                        .flat_map(|fields| fields.clone()),
                    )
                }
                Some(row)
            })
            .collect();
        (vehicles, exits)
    }
}

fn identity(trip: &Trip) -> Value {
    json!({"id": trip.id, "slot": trip.slot, "kind": trip.kind, "origin": ROADS[trip.origin]})
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;

    use super::*;
    use crate::{
        identity::VehicleId,
        queue::{Body, Profile},
    };

    fn config() -> Config {
        Config {
            trips: (0..3)
                .map(|index| Trip {
                    slot: index * 2,
                    id: VehicleId::named("test", &index.to_string()),
                    kind: "car".to_owned(),
                    origin: 0,
                    created_tick: 1,
                    profile: Profile {
                        length: 2,
                        top_speed: 3,
                        acceleration: 1,
                        braking: 1,
                    },
                })
                .collect(),
            lengths: [5; 5],
            paths: std::array::from_fn(|_| vec![[0, 0], [3, 4]]),
            surface_limit: 3,
            gap: 1,
            stop_line: 1,
            surface_capacity: 1,
            freeway_capacity: 1,
        }
    }

    #[test]
    fn compensated_lengths_preserve_small_terms() {
        assert_eq!(
            compensated_sum(&[1e16, 1.0, 1.0]).to_bits(),
            (1e16_f64 + 2.0).to_bits()
        );
    }

    #[test]
    fn rear_crosses_previous_road_and_endpoints_clamp() {
        let geometry = Geometry::new(&config());
        assert_eq!(
            geometry.position(1, -1, Some(0)).map(f64::to_bits),
            [2.4000000000000004_f64, 3.2_f64].map(f64::to_bits)
        );
        assert_eq!(
            geometry.position(1, -1, None).map(f64::to_bits),
            [0.0_f64; 2].map(f64::to_bits)
        );
        assert_eq!(
            geometry.position(1, 20, None).map(f64::to_bits),
            [3.0_f64, 4.0].map(f64::to_bits)
        );
    }

    #[test]
    fn rows_keep_offmap_identity_and_use_last_live_body_for_exit() {
        let cfg = config();
        let geometry = Geometry::new(&cfg);
        let prior = Sample {
            bodies: BTreeMap::from([(
                1,
                (
                    4,
                    Body {
                        trip: 1,
                        front: 4,
                        speed: 3,
                        entering_from: Some(2),
                    },
                ),
            )]),
            outside: 1,
            departures: Vec::new(),
        };
        let end = Sample {
            bodies: BTreeMap::from([(
                0,
                (
                    2,
                    Body {
                        trip: 0,
                        front: 1,
                        speed: 1,
                        entering_from: Some(0),
                    },
                ),
            )]),
            outside: 1,
            departures: vec![1],
        };
        let (vehicles, exits) = geometry.rows(&cfg, &[0, 2], &[prior, end]);
        assert_eq!(vehicles.len(), 2);
        assert_eq!(vehicles[0]["rear"], -1);
        assert_eq!(vehicles[0]["entering_from"], "us101");
        assert_eq!(vehicles[1]["slot"], 4);
        assert_eq!(vehicles[1]["status"], "offmap");
        assert!(vehicles[1]["front_xy"].is_null());
        assert!(vehicles[0].get("previous_substep_speed").is_none());
        assert!(vehicles[0].get("braking").is_none());
        assert_eq!(exits.len(), 1);
        assert_eq!(exits[0]["speed"], 1);
        assert_eq!(exits[0]["front"], 5);
        assert_eq!(exits[0]["entering_from"], "surface");
    }
    #[test]
    fn every_fixture_integer_position_matches_python_315_bits()
    -> Result<(), Box<dyn std::error::Error>> {
        let fixture: Value = serde_json::from_str(include_str!(
            "../../../../prototypes/milestones/fixtures/v1/queue.json"
        ))?;
        let cfg = Config::load(&fixture["body"])?;
        let geometry = Geometry::new(&cfg);
        // FNV-1a over Python 3.15 on_road's little-endian f64 bytes, including
        // thirty pixels beyond each end. This checks every integer position;
        // production geometry still computes the interpolation directly.
        let expected = [
            310860744992097900_u64,
            3777252392019782066,
            9341681583825818741,
            13953437691613714136,
            5735675837795904922,
        ];
        for (road, expected) in expected.into_iter().enumerate() {
            let mut hash = 14695981039346656037_u64;
            for distance in -30..=cfg.lengths[road] + 30 {
                for coordinate in geometry.position(road, distance, None) {
                    for byte in coordinate.to_le_bytes() {
                        hash = (hash ^ u64::from(byte)).wrapping_mul(1099511628211);
                    }
                }
            }
            assert_eq!(hash, expected, "{} coordinate bits", ROADS[road]);
        }
        Ok(())
    }
}
