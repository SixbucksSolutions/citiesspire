//! Integer-substep movement port of the Python guided queue model.

use std::collections::{BTreeMap, BTreeSet, VecDeque};

use super::{BRIDGE, Body, Config, FREEWAY, I280, Profile, STEPS, SURFACE, Sample, US101};

#[derive(Default)]
pub(super) struct Motion {
    lanes: [VecDeque<Body>; 5],
    // Grants belong to the ordered set of incoming roads. The surface-only
    // approach and the two-road approach after opening have different keys.
    grants: [Option<usize>; 3],
}

fn braking_distance(speed: i32, braking: i32) -> i32 {
    (1..=speed)
        .rev()
        .step_by(usize::try_from(braking).unwrap_or(1))
        .sum()
}

fn moved(body: Body, limit: i32, road: usize, cfg: &Config) -> Body {
    let profile = cfg.trips[body.trip].profile;
    let room = (limit - body.front).max(0);
    let top = if road == SURFACE {
        profile.top_speed.min(cfg.surface_limit)
    } else {
        profile.top_speed
    };
    let mut speed = if body.speed > top {
        top.max(body.speed - profile.braking)
    } else {
        top.min(body.speed + profile.acceleration)
    };
    while speed > 1 && braking_distance(speed, profile.braking) > room {
        speed -= 1;
    }
    speed = speed.min(room);
    Body {
        front: body.front + speed,
        speed,
        ..body
    }
}

impl Motion {
    fn tail(&self, road: usize, cfg: &Config) -> i32 {
        self.lanes[road].back().map_or(cfg.lengths[road], |body| {
            body.front - cfg.trips[body.trip].profile.length
        })
    }

    fn move_lane(&mut self, road: usize, mut limit: i32, follower: Option<i32>, cfg: &Config) {
        for body in &mut self.lanes[road] {
            *body = moved(*body, limit, road, cfg);
            limit = body.front - cfg.trips[body.trip].profile.length - cfg.gap;
            if let Some(stop) = follower {
                limit = limit.min(stop);
            }
        }
    }

    fn route(&self, destinations: &[usize], profile: Profile, cfg: &Config) -> usize {
        // Destination order breaks equal costs, matching Python min().
        destinations
            .iter()
            .copied()
            .min_by_key(|&road| {
                let speed = if road == SURFACE {
                    cfg.surface_limit
                } else {
                    profile.top_speed
                };
                i64::from(cfg.lengths[road] / speed)
                    + i64::try_from(self.lanes[road].len() * (STEPS / 2)).unwrap_or(i64::MAX / 2)
            })
            .unwrap_or(BRIDGE)
    }

    fn junction(&mut self, sources: &[usize], destinations: &[usize], grant: usize, cfg: &Config) {
        let mut committed = self.grants[grant];
        let mut candidate: Option<usize> = None;
        for &road in sources {
            let Some(head) = self.lanes[road].front() else {
                continue;
            };
            let remaining = cfg.lengths[road] - head.front;
            if remaining < cfg.stop_line {
                committed = Some(head.trip);
            }
            let profile = cfg.trips[head.trip].profile;
            if remaining <= cfg.stop_line + braking_distance(profile.top_speed, profile.braking)
                && candidate
                    .is_none_or(|previous| cfg.trips[head.trip].slot < cfg.trips[previous].slot)
            {
                candidate = Some(head.trip);
            }
        }
        let mut winner = None;
        let mut target = BRIDGE;
        if candidate.is_some()
            && destinations
                .iter()
                .all(|&road| self.tail(road, cfg) >= cfg.gap)
        {
            winner = committed.or(candidate);
            if let Some(trip) = winner {
                target = self.route(destinations, cfg.trips[trip].profile, cfg);
                self.grants[grant] = winner;
            }
        }
        for &road in sources {
            let Some(head) = self.lanes[road].front() else {
                continue;
            };
            let end = cfg.lengths[road];
            if Some(head.trip) != winner {
                self.move_lane(road, end - cfg.stop_line, None, cfg);
                continue;
            }
            self.move_lane(
                road,
                end + self.tail(target, cfg) - cfg.gap,
                Some(end - cfg.stop_line),
                cfg,
            );
            if self.lanes[road]
                .front()
                .is_some_and(|body| body.front >= end)
                && let Some(head) = self.lanes[road].pop_front()
            {
                self.lanes[target].push_back(Body {
                    front: head.front - end,
                    entering_from: Some(road),
                    ..head
                });
                self.grants[grant] = None;
            }
        }
    }

    fn snapshot(&self, pending: &[VecDeque<usize>; 2], finished: &[usize]) -> Sample {
        let bodies: BTreeMap<_, _> = self
            .lanes
            .iter()
            .enumerate()
            .flat_map(|(road, lane)| lane.iter().map(move |&body| (body.trip, (road, body))))
            .collect();
        Sample {
            bodies,
            outside: pending.iter().map(VecDeque::len).sum(),
            departures: finished.to_vec(),
        }
    }

    pub(super) fn advance(
        &mut self,
        cfg: &Config,
        eligible: &[usize],
        freeway: bool,
    ) -> Vec<Sample> {
        let routes: &[usize] = if freeway {
            &[SURFACE, FREEWAY]
        } else {
            &[SURFACE]
        };
        let present: BTreeSet<_> = self.lanes.iter().flatten().map(|body| body.trip).collect();
        let mut pending: [VecDeque<usize>; 2] = Default::default();
        for &trip in eligible {
            if !present.contains(&trip) {
                pending[cfg.trips[trip].origin].push_back(trip);
            }
        }
        let capacity = if freeway {
            cfg.freeway_capacity
        } else {
            cfg.surface_capacity
        };
        let mut finished = Vec::new();
        let mut frames = vec![self.snapshot(&pending, &finished)];
        for substep in 0..STEPS {
            let end = cfg.lengths[BRIDGE];
            let can_exit = substep % (STEPS / capacity) == 0;
            let limit = if can_exit
                && self.lanes[BRIDGE]
                    .front()
                    .is_some_and(|&head| moved(head, end, BRIDGE, cfg).front == end)
            {
                end
            } else {
                end - 1
            };
            self.move_lane(BRIDGE, limit, None, cfg);
            if self.lanes[BRIDGE]
                .front()
                .is_some_and(|head| head.front == end)
                && let Some(head) = self.lanes[BRIDGE].pop_front()
            {
                finished.push(head.trip);
            }
            self.junction(routes, &[BRIDGE], if freeway { 2 } else { 0 }, cfg);
            self.junction(&[US101, I280], routes, 1, cfg);
            for road in [US101, I280] {
                if let Some(&trip) = pending[road].front() {
                    let length = cfg.trips[trip].profile.length;
                    if self.tail(road, cfg) >= length + cfg.gap {
                        pending[road].pop_front();
                        self.lanes[road].push_back(Body {
                            trip,
                            front: length,
                            speed: 0,
                            entering_from: None,
                        });
                    }
                }
            }
            frames.push(self.snapshot(&pending, &finished));
        }
        frames
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{identity::VehicleId, queue::Trip};

    fn config() -> Config {
        Config {
            trips: (0..2)
                .map(|slot| Trip {
                    slot,
                    id: VehicleId::named("test", &slot.to_string()),
                    kind: "car".to_owned(),
                    origin: slot,
                    created_tick: 1,
                    profile: Profile {
                        length: 10,
                        top_speed: 11,
                        acceleration: 3,
                        braking: 3,
                    },
                })
                .collect(),
            lengths: [100; 5],
            paths: Default::default(),
            surface_limit: 6,
            gap: 5,
            stop_line: 22,
            surface_capacity: 2,
            freeway_capacity: 6,
        }
    }

    #[test]
    fn braking_and_surface_limit_are_gradual() {
        let cfg = config();
        let body = Body {
            trip: 0,
            front: 10,
            speed: 11,
            entering_from: None,
        };
        let slowed = moved(body, 100, SURFACE, &cfg);
        assert_eq!((slowed.front, slowed.speed), (18, 8));
        let stopped = moved(body, 10, BRIDGE, &cfg);
        assert_eq!((stopped.front, stopped.speed), (10, 0));
        assert_eq!(braking_distance(11, 3), 26);
    }

    #[test]
    fn admission_and_drain_preserve_trip_identity() {
        let cfg = config();
        let mut motion = Motion::default();
        let frames = motion.advance(&cfg, &[0, 1], false);
        assert_eq!(frames.len(), STEPS + 1);
        assert_eq!(frames[0].outside, 2);
        assert_eq!(frames[1].outside, 0);
        assert_eq!(frames[1].bodies[&0].1.front, 10);
        let mut waiting = vec![0, 1];
        for _ in 0..100 {
            let frames = motion.advance(&cfg, &waiting, false);
            for trip in &frames[STEPS].departures {
                waiting.retain(|entry| entry != trip);
            }
        }
        assert!(waiting.is_empty());
        assert!(motion.lanes.iter().all(VecDeque::is_empty));
    }

    #[test]
    fn closed_bridge_gate_does_not_accelerate_into_the_end() {
        let cfg = config();
        let mut motion = Motion::default();
        motion.lanes[BRIDGE].push_back(Body {
            trip: 0,
            front: 99,
            speed: 0,
            entering_from: Some(SURFACE),
        });
        let frames = motion.advance(&cfg, &[0], false);
        assert_eq!(frames[1].departures, vec![0]);
        assert!(frames[1].bodies.is_empty());
        assert_eq!(frames[STEPS].departures, vec![0]);
    }

    #[test]
    fn junction_grant_keeps_followers_behind_the_stop_line() {
        let cfg = config();
        let mut motion = Motion::default();
        motion.lanes[US101].push_back(Body {
            trip: 0,
            front: 99,
            speed: 2,
            entering_from: None,
        });
        motion.lanes[US101].push_back(Body {
            trip: 1,
            front: 75,
            speed: 11,
            entering_from: None,
        });
        motion.junction(&[US101, I280], &[SURFACE], 1, &cfg);
        assert_eq!(motion.lanes[SURFACE][0].trip, 0);
        assert_eq!(motion.lanes[SURFACE][0].entering_from, Some(US101));
        assert!(motion.lanes[US101][0].front <= cfg.lengths[US101] - cfg.stop_line);
        // The winner's tail still blocks both incoming approaches.
        let previous = motion.lanes[US101][0].front;
        motion.junction(&[US101, I280], &[SURFACE], 1, &cfg);
        assert!(motion.lanes[US101][0].front <= cfg.lengths[US101] - cfg.stop_line);
        assert!(motion.lanes[US101][0].front >= previous);
    }
}
