//! Passing a slower truck on the lane beside it, and moving back.
//!
//! A pass starts only when the complete excursion can be reserved inside one
//! link. Permission changes neither the route nor any commitment to cross a
//! boundary or exit.
use super::{GAP, LaneTraffic, Limit, Traffic, length, stop_distance, top_speed};

/// One half of a lane change, before the movement it applies to. A start
/// occupies both lanes and leaves the pose on `from`. A finish releases
/// `from` and moves the pose to `to`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct LaneChange {
    pub vehicle: u32,
    pub from: usize,
    pub to: usize,
    pub start: bool,
}

/// Movements one lane change takes, three seconds.
pub(super) const CHANGE: u64 = 36;

pub(super) fn longitudinal_cap() -> i32 {
    // Three seconds over an assumed 3.6 m lane width. Round down to keep
    // longitudinal and lateral motion within the same car speed budget.
    (top_speed(false).pow(2) - 100 * 100).isqrt()
}

/// A reserved excursion from `home` to `away` and back, in movement indices.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Pass {
    pub vehicle: u32,
    pub home: usize,
    pub away: usize,
    pub start: u64,
    pub returning: u64,
}

impl Pass {
    /// The same pass with lanes numbered from `first`.
    pub(crate) fn shift(self, first: usize) -> Self {
        Self {
            home: first + self.home,
            away: first + self.away,
            ..self
        }
    }
}

/// Can a vehicle cruise for this many steps without a single forced brake?
/// Work forward through its leaders. After every move the required clear
/// distance is stop_distance(v) - v. If a leader must travel to make room,
/// prove exactly that many cruise steps for it too. The relative gap is
/// linear until then, then worst with that leader stopped. Check both ends.
/// Treat the last possible tail across the downstream boundary as a fixed wall.
fn cruise(
    lane: &LaneTraffic,
    ahead: usize,
    end: i32,
    mut front: i32,
    mut speed: i32,
    mut steps: i32,
) -> bool {
    for leader in lane.bodies.range(..ahead).rev() {
        let spare = leader.clearance() - front - (stop_distance(speed) - speed);
        if spare < 0 {
            return false;
        }
        let need = steps * speed - spare;
        if need <= 0 {
            return true;
        }
        if leader.speed != top_speed(leader.truck) || need > steps * leader.speed {
            return false;
        }
        front = leader.front;
        speed = leader.speed;
        steps = (need + speed - 1) / speed;
    }
    front + speed * (steps - 1) + stop_distance(speed) <= end - length(true) - GAP
}

impl Traffic {
    /// Passes under way.
    pub fn passes(&self) -> &[Pass] {
        &self.passes
    }

    /// Lane changes that began or finished in the latest movement.
    pub fn lane_changes(&self) -> &[LaneChange] {
        &self.changes
    }

    /// Every pass that could safely begin now, by vehicle number and then
    /// lane. Several can want the same space. Covers drivers with permission,
    /// or `everyone` to see what others are missing.
    pub fn opportunities(&self, step: u64, everyone: bool) -> Vec<Pass> {
        let mut out = Vec::new();
        let slow = top_speed(true);
        let fast = top_speed(false);
        for (home, spec) in self.map.lanes.iter().enumerate() {
            let source = &self.lanes[home];
            if spec.beside.is_empty() || source.locked {
                continue;
            }
            let end = spec.length_mm;
            for (i, truck) in source.bodies.iter().enumerate() {
                if !truck.truck || truck.speed != slow {
                    continue;
                }
                let Some(car) = source.bodies.get(i + 1) else {
                    continue;
                };
                let gap = truck.front - car.front;
                // A cruising truck within 50 m costs a faster car speed
                // soon. Stay clear of inlet crossings and their braking area.
                if car.truck
                    || !(everyone || car.may_pass)
                    || car.speed < slow
                    || car.front < 100_000
                    || gap > 50_000
                    || truck.clearance() - car.front < stop_distance(slow) - slow
                {
                    continue;
                }
                // Bound the time to clear the truck. No closing credit during
                // the outward change or ten steps to regain car cruise.
                let needed = gap + length(false) + GAP + stop_distance(slow);
                let passing = (needed + fast - slow - 1) / (fast - slow);
                let return_in = CHANGE + 10 + u64::from(passing.cast_unsigned());
                let Ok(horizon) = i32::try_from(return_in + CHANGE + 1) else {
                    continue;
                };
                if !cruise(source, i, end, truck.front, slow, horizon)
                    || !cruise(source, i, end, car.front, fast, horizon)
                {
                    continue;
                }
                for &away in &spec.beside {
                    let target = &self.lanes[away];
                    let j = target.bodies.partition_point(|b| b.front > car.front);
                    if target.locked
                        || target.bodies.get(j).is_some_and(|follower| {
                            car.clearance() - follower.front < stop_distance(follower.speed)
                        })
                        || !cruise(target, j, end, car.front, fast, horizon)
                    {
                        continue;
                    }
                    out.push(Pass {
                        vehicle: car.number,
                        home,
                        away,
                        start: step,
                        returning: step + return_in,
                    });
                }
            }
        }
        // Resolve all requests from the same snapshot by vehicle number, then
        // lane. A reservation owns both lanes.
        out.sort_unstable_by_key(|p| (p.vehicle, p.away));
        out
    }

    fn transition(
        &mut self,
        vehicle: u32,
        from: usize,
        to: usize,
        start: bool,
    ) -> Result<(), String> {
        // Verify the reservation against the live gaps on both entry and
        // release. A new hold uses the pre-move rear, so its follower must
        // have room for the full next move as well as subsequent braking.
        let source = &self.lanes[from].bodies;
        let i = source
            .iter()
            .position(|b| b.number == vehicle)
            .ok_or("Missing changing car")?;
        let car = &source[i];
        let target = &self.lanes[to].bodies;
        let j = target.partition_point(|b| b.front > car.front);
        if (j > 0 && target[j - 1].clearance() - car.front < stop_distance(car.speed) - car.speed)
            || target.get(j).is_some_and(|rear| {
                car.clearance() - rear.front
                    < stop_distance(rear.speed) - if start { 0 } else { rear.speed }
            })
        {
            return Err(format!("Unsafe reserved gap for vehicle {vehicle}"));
        }
        if start {
            self.lanes[from].changing = Some(vehicle);
        } else {
            let source = &mut self.lanes[from];
            let car = source.bodies.remove(i).ok_or("Missing changing car")?;
            source.changing = None;
            let target = &mut self.lanes[to];
            target.hold = None;
            target.bodies.insert(j, car);
            if let Some(watch) = self.watch.as_mut().filter(|w| w.number == vehicle) {
                watch.lane = Some(to);
            }
        }
        self.changes.push(LaneChange {
            vehicle,
            from,
            to,
            start,
        });
        Ok(())
    }

    fn hold(&mut self, vehicle: u32, from: usize, to: usize) -> Result<(), String> {
        let car = self.lanes[from]
            .bodies
            .iter()
            .find(|b| b.number == vehicle)
            .ok_or("Missing passing car")?;
        self.lanes[to].hold = Some(Limit {
            front: car.clearance(),
            reason: "changing",
            leader: Some(vehicle),
        });
        Ok(())
    }

    pub(super) fn pass(&mut self, step: u64) -> Result<(), String> {
        // Drivers look for a pass once a second.
        if step.is_multiple_of(12) {
            for p in self.opportunities(step, false) {
                if !self.lanes[p.home].locked && !self.lanes[p.away].locked {
                    self.lanes[p.home].locked = true;
                    self.lanes[p.away].locked = true;
                    self.passes.push(p);
                }
            }
        }
        let mut i = 0;
        while let Some(&p) = self.passes.get(i) {
            if step == p.start {
                self.transition(p.vehicle, p.home, p.away, true)?;
            }
            if step < p.start + CHANGE {
                self.hold(p.vehicle, p.home, p.away)?;
            } else if step == p.start + CHANGE {
                self.transition(p.vehicle, p.home, p.away, false)?;
            } else if step == p.returning + CHANGE {
                self.transition(p.vehicle, p.away, p.home, false)?;
                self.lanes[p.home].locked = false;
                self.lanes[p.away].locked = false;
                self.passes.remove(i);
                continue;
            } else if step >= p.returning {
                if step == p.returning {
                    self.transition(p.vehicle, p.away, p.home, true)?;
                }
                self.hold(p.vehicle, p.away, p.home)?;
            }
            i += 1;
        }
        Ok(())
    }
}
