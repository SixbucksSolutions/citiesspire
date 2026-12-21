//! A deliberately narrow #0055 policy for the full day. Pass a slower truck
//! only when a complete excursion can be reserved inside one deck section.
//! Permission changes neither the route cursor nor any longitudinal grant.
use super::{GAP, Lane, Limit, Network, Road, length, stop_distance, top_speed};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::day) enum Policy {
    Mandatory,
    All,
    Mixed,
    Toggle(u32),
}

impl Policy {
    pub(in crate::day) fn allows(self, west: bool, slot: u32) -> bool {
        match self {
            Self::Mandatory => false,
            Self::All => true,
            Self::Mixed => slot.is_multiple_of(2),
            Self::Toggle(extra) => slot.is_multiple_of(2) || (west && slot == extra),
        }
    }
}

/// Pre-movement transitions. A start holds both links and leaves the pose
/// on `from`. A finish releases `from` and moves the pose to `to`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::day) struct LaneEvent {
    pub slot: u32,
    pub from: usize,
    pub to: usize,
    pub start: bool,
}

const CHANGE: u64 = 36;

pub(super) fn longitudinal_cap() -> i32 {
    // Three seconds over an assumed 3.6 m lane width. Round down to keep
    // longitudinal and lateral motion within the same car speed budget.
    (top_speed(false).pow(2) - 100 * 100).isqrt()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::day) struct Pass {
    pub slot: u32,
    pub home: usize,
    pub away: usize,
    pub start: u64,
    pub returning: u64,
}

pub(super) struct Passing {
    pub(super) policy: Policy,
    west: bool,
    adjacent: Vec<(usize, Vec<usize>)>,
    active: Vec<Pass>,
}

impl Passing {
    pub(super) fn new(net: &Network, west: bool) -> Self {
        let deck: Vec<_> = net
            .links
            .iter()
            .enumerate()
            .filter_map(|(i, link)| {
                let (_, tail) = link.key.split_once(".deck.D")?;
                let (lane, section) = tail.split_once(".part.")?;
                Some((i, lane.parse::<u8>().ok()?, section))
            })
            .collect();
        let adjacent = deck
            .iter()
            .map(|&(i, lane, section)| {
                let peers = deck
                    .iter()
                    .filter_map(|&(j, other, part)| {
                        (section == part
                            && lane.abs_diff(other) == 1
                            && net.links[i].length == net.links[j].length)
                            .then_some(j)
                    })
                    .collect();
                (i, peers)
            })
            .collect();
        Self {
            policy: Policy::Mandatory,
            west,
            adjacent,
            active: Vec::new(),
        }
    }
}

/// Can a vehicle cruise for this many steps without a single forced brake?
/// Work forward through its leaders. After every move the required clear
/// distance is stop_distance(v) - v. If a leader must travel to make room,
/// prove exactly that many cruise steps for it too. The relative gap is
/// linear until then, then worst with that leader stopped. Check both ends.
/// Treat the last possible tail across the downstream seam as a fixed wall.
fn cruise(
    lane: &Lane,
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

impl Road<'_> {
    pub(in crate::day) fn active_passes(&self) -> &[Pass] {
        &self.passing.active
    }

    pub(in crate::day) fn set_policy(&mut self, policy: Policy) {
        self.passing.policy = policy;
    }

    fn proposals(&self, step: u64, policy: Policy) -> Vec<Pass> {
        let mut out = Vec::new();
        let slow = top_speed(true);
        let fast = top_speed(false);
        for &(home, ref adjacent) in &self.passing.adjacent {
            let source = &self.lanes[home];
            if source.locked {
                continue;
            }
            let end = self.net.links[home].length;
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
                    || !policy.allows(self.passing.west, car.slot)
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
                for &away in adjacent {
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
                        slot: car.slot,
                        home,
                        away,
                        start: step,
                        returning: step + return_in,
                    });
                }
            }
        }
        // Resolve all requests from the same snapshot by stable slot, then
        // adjacent link in network order. A reservation owns both sections.
        out.sort_unstable_by_key(|p| (p.slot, p.away));
        out
    }

    fn transition(&mut self, slot: u32, from: usize, to: usize, start: bool) -> Result<(), String> {
        // Verify the reservation against the live gaps on both entry and
        // release. A new hold uses the pre-move rear, so its follower must
        // have room for the full next move as well as subsequent braking.
        let source = &self.lanes[from].bodies;
        let i = source
            .iter()
            .position(|b| b.slot == slot)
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
            return Err(format!("Unsafe reserved gap for slot {slot}"));
        }
        if start {
            self.lanes[from].changing = Some(slot);
        } else {
            let source = &mut self.lanes[from];
            let car = source.bodies.remove(i).ok_or("Missing changing car")?;
            source.changing = None;
            let target = &mut self.lanes[to];
            target.hold = None;
            target.bodies.insert(j, car);
            if self.selected == Some(slot) {
                self.selected_link = Some(to);
            }
        }
        self.lane_events.push(LaneEvent {
            slot,
            from,
            to,
            start,
        });
        Ok(())
    }

    fn hold(&mut self, slot: u32, from: usize, to: usize) -> Result<(), String> {
        let car = self.lanes[from]
            .bodies
            .iter()
            .find(|b| b.slot == slot)
            .ok_or("Missing passing car")?;
        self.lanes[to].hold = Some(Limit {
            front: car.clearance(),
            reason: "changing",
            leader: Some(slot),
        });
        Ok(())
    }

    pub(super) fn pass(&mut self, step: u64) -> Result<(), String> {
        self.lane_events.clear();
        if step.is_multiple_of(12) {
            for p in self.proposals(step, self.passing.policy) {
                if !self.lanes[p.home].locked && !self.lanes[p.away].locked {
                    self.lanes[p.home].locked = true;
                    self.lanes[p.away].locked = true;
                    self.passing.active.push(p);
                }
            }
        }
        let mut i = 0;
        while let Some(&p) = self.passing.active.get(i) {
            if step == p.start {
                self.transition(p.slot, p.home, p.away, true)?;
            }
            if step < p.start + CHANGE {
                self.hold(p.slot, p.home, p.away)?;
            } else if step == p.start + CHANGE {
                self.transition(p.slot, p.home, p.away, false)?;
            } else if step == p.returning + CHANGE {
                self.transition(p.slot, p.away, p.home, false)?;
                self.lanes[p.home].locked = false;
                self.lanes[p.away].locked = false;
                self.passing.active.remove(i);
                continue;
            } else if step >= p.returning {
                if step == p.returning {
                    self.transition(p.slot, p.away, p.home, true)?;
                }
                self.hold(p.slot, p.away, p.home)?;
            }
            i += 1;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
