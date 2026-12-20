//! Measurements of physical samples, with road visits credited only on exit.

use std::collections::{BTreeMap, BTreeSet, VecDeque};

use serde_json::{Value, json};

use super::{ROADS, STEPS, Sample};

#[derive(Default)]
pub(super) struct Stats {
    tick: usize,
    visits: BTreeMap<usize, BTreeSet<usize>>,
    finished: BTreeSet<usize>,
    wait: [usize; 5],
    completed: [usize; 5],
    outside: usize,
    recent: VecDeque<([f64; 5], [usize; 5])>,
    speed: [f64; 5],
    count: [usize; 5],
}

// The public measurement contract uses floating point vehicle-ticks and means,
// including the same conversion of integer denominators as the Python model.
#[expect(
    clippy::cast_precision_loss,
    reason = "measurement JSON requires floating point ratios of integer sample counts"
)]
fn number(value: usize) -> f64 {
    value as f64
}

impl Stats {
    pub(super) fn record(&mut self, tick: usize, frames: &[Sample]) -> Value {
        assert_eq!(tick, self.tick + 1, "metrics require consecutive ticks");
        assert_eq!(frames.len(), STEPS + 1, "metrics require every substep");
        for (substep, sample) in frames.iter().enumerate() {
            for (&trip, &(road, _)) in &sample.bodies {
                self.visits.entry(trip).or_default().insert(road);
            }
            for &trip in &sample.departures {
                if self.finished.insert(trip)
                    && let Some(roads) = self.visits.remove(&trip)
                {
                    for road in roads {
                        self.completed[road] += 1;
                    }
                }
            }
            if substep == 0 {
                continue;
            }
            let mut speeds = [0.0; 5];
            let mut counts = [0; 5];
            for &(road, body) in sample.bodies.values() {
                speeds[road] += f64::from(body.speed);
                counts[road] += 1;
                self.wait[road] += usize::from(body.speed == 0);
            }
            self.outside += sample.outside;
            self.recent.push_back((speeds, counts));
            for road in 0..ROADS.len() {
                self.speed[road] += speeds[road];
                self.count[road] += counts[road];
            }
            if self.recent.len() > 5 * STEPS
                && let Some((expired_speeds, expired_counts)) = self.recent.pop_front()
            {
                for road in 0..ROADS.len() {
                    self.speed[road] -= expired_speeds[road];
                    self.count[road] -= expired_counts[road];
                }
            }
        }
        self.tick = tick;
        // The length assertion above guarantees the final committed sample.
        self.reading(tick, &frames[STEPS])
    }

    fn reading(&self, tick: usize, sample: &Sample) -> Value {
        let mut counts = [0; 5];
        let mut stopped = [0; 5];
        for &(road, body) in sample.bodies.values() {
            counts[road] += 1;
            stopped[road] += usize::from(body.speed == 0);
        }
        let roads: serde_json::Map<String, Value> = ROADS
            .iter()
            .enumerate()
            .map(|(road, name)| {
                let speed =
                    (self.count[road] > 0).then(|| self.speed[road] / number(self.count[road]));
                (
                    (*name).to_owned(),
                    json!({
                        "onmap": counts[road], "stopped": stopped[road],
                        "speed": speed, "wait": number(self.wait[road]) / number(STEPS),
                        "completed": self.completed[road],
                    }),
                )
            })
            .collect();
        json!({
            "tick": tick, "substep": STEPS, "roads": roads,
            "wait": number(self.wait.iter().sum::<usize>() + self.outside) / number(STEPS),
            "offmap_wait": number(self.outside) / number(STEPS),
            "completed": self.finished.len(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::queue::Body;

    fn frame(road: usize, speed: i32, outside: usize) -> Sample {
        Sample {
            bodies: BTreeMap::from([(
                7,
                (
                    road,
                    Body {
                        trip: 7,
                        front: 10,
                        speed,
                        entering_from: None,
                    },
                ),
            )]),
            outside,
            departures: Vec::new(),
        }
    }

    #[test]
    fn excludes_frame_zero_from_wait_and_speed_but_records_visits() {
        let mut stats = Stats::default();
        let mut frames = vec![frame(0, 999, 999)];
        frames.extend((1..=STEPS).map(|_| frame(4, 0, 2)));
        let reading = stats.record(1, &frames);
        assert_eq!(reading["roads"]["us101"]["speed"], Value::Null);
        assert_eq!(reading["roads"]["bridge"]["wait"], json!(1.0));
        assert_eq!(reading["offmap_wait"], json!(2.0));
        assert_eq!(reading["wait"], json!(3.0));
        assert_eq!(reading["completed"], json!(0));
        let departed: Vec<_> = (0..=STEPS)
            .map(|_| Sample {
                bodies: BTreeMap::new(),
                outside: 0,
                departures: vec![7],
            })
            .collect();
        let reading = stats.record(2, &departed);
        assert_eq!(reading["completed"], json!(1));
        assert_eq!(reading["roads"]["us101"]["completed"], json!(1));
        assert_eq!(reading["roads"]["bridge"]["completed"], json!(1));
        assert_eq!(reading["roads"]["surface"]["completed"], json!(0));
    }

    #[test]
    fn speed_window_expires_after_sixty_substeps() {
        let mut stats = Stats::default();
        for tick in 1..=6 {
            let speed = if tick == 1 { 60 } else { 12 };
            let frames: Vec<_> = (0..=STEPS).map(|_| frame(2, speed, 0)).collect();
            let reading = stats.record(tick, &frames);
            if tick == 2 {
                assert_eq!(reading["roads"]["surface"]["speed"], json!(36.0));
            }
            if tick == 6 {
                assert_eq!(reading["roads"]["surface"]["speed"], json!(12.0));
                assert_eq!(reading["roads"]["surface"]["onmap"], json!(1));
                assert_eq!(reading["roads"]["surface"]["stopped"], json!(0));
            }
        }
        let empty: Vec<_> = (0..=STEPS)
            .map(|_| Sample {
                bodies: BTreeMap::new(),
                outside: 0,
                departures: Vec::new(),
            })
            .collect();
        for tick in 7..=11 {
            let reading = stats.record(tick, &empty);
            if tick == 11 {
                assert_eq!(reading["roads"]["surface"]["speed"], Value::Null);
            }
        }
    }
}
