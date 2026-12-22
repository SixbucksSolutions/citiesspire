//! One direction of the peak. The five paths are disjoint, with no passing
//! or lane changes. Share the two boundary meters across all five paths.
use super::Counts;
use crate::workday::DemandEvent;
use std::collections::VecDeque;

#[cfg(test)]
pub(crate) use citiesspire_traffic_sim::motion::BRAKE;
pub(crate) use citiesspire_traffic_sim::motion::{
    CAR_SPEED, GAP, length, next_speed, safe_speed, stop_distance, top_speed,
};

const LANES: [u8; 5] = [1, 2, 3, 4, 5];
pub(super) const DECK_START: i32 = 180 * 12 * CAR_SPEED;
pub(super) const EXIT_START: i32 = DECK_START + 7_200_000;
pub(super) const END: i32 = EXIT_START + DECK_START;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Pose {
    pub slot: u32,
    pub lane: u8,
    pub front: i32,
    pub speed: i32,
}

struct Body {
    pose: Pose,
    truck: bool,
}

impl Body {
    fn clearance(&self) -> i32 {
        self.pose.front - length(self.truck) - GAP
    }

    fn remaining(&self) -> i32 {
        END + length(self.truck) - self.pose.front
    }

    fn advance(&mut self, leader_limit: Option<i32>) {
        let room = leader_limit.map_or_else(|| self.remaining() - 1, |x| x - self.pose.front);
        let speed = next_speed(self.pose.speed, self.truck, room, leader_limit.is_some());
        self.pose.speed = speed;
        self.pose.front += speed;
    }
}

pub(crate) struct Meter {
    rate: u64,
    next: u64,
}

impl Meter {
    pub(crate) fn new(rate: u64) -> Self {
        Self { rate, next: 0 }
    }

    pub(crate) fn open(&self, step: u64) -> bool {
        step * self.rate >= self.next
    }

    pub(crate) fn serve(&mut self, step: u64, truck: bool) {
        let now = step * self.rate;
        debug_assert!(self.next <= now);
        // Carry only the fractional overshoot from rounding a service
        // instant up to the next step. Idle time cannot bank extra grants.
        if now - self.next >= self.rate {
            self.next = now;
        }
        self.next += 3_600 * 12 * if truck { 2 } else { 1 };
    }
}

#[derive(Default)]
struct Lane {
    pending: VecDeque<usize>,
    bodies: VecDeque<Body>,
    // Only the leading vehicle can hold a future cruise-speed exit grant.
    reserved: bool,
}

pub(super) struct Road<'a> {
    requests: &'a [DemandEvent],
    requested: usize,
    arrived: usize,
    lanes: [Lane; LANES.len()],
    entrance: Meter,
    exit: Meter,
}

impl<'a> Road<'a> {
    pub(super) fn new(requests: &'a [DemandEvent], west: bool) -> Result<Self, String> {
        let direction = if west { "west" } else { "east" };
        if requests.iter().any(|r| r.direction != direction)
            || requests
                .windows(2)
                .any(|w| w[0].slot >= w[1].slot || w[0].second > w[1].second)
        {
            return Err(format!(
                "Invalid {direction} peak request order or direction"
            ));
        }
        Ok(Self {
            requests,
            requested: 0,
            arrived: 0,
            lanes: Default::default(),
            entrance: Meter::new(if west { 10_800 } else { 12_000 }),
            exit: Meter::new(if west { 6_500 } else { 7_500 }),
        })
    }

    fn admit(&mut self, step: u64) {
        if !self.entrance.open(step) {
            return;
        }
        // The earliest request with physical space wins, without a blocked
        // lane preventing other lanes from using their remaining space.
        let entry = self
            .lanes
            .iter()
            .enumerate()
            .filter_map(|(i, lane)| {
                let &index = lane.pending.front()?;
                let r = &self.requests[index];
                let room = lane.bodies.back().map_or(END, Body::clearance) - length(r.truck);
                (room >= 0).then_some((index, i, room))
            })
            .min();
        if let Some((index, i, room)) = entry {
            let r = &self.requests[index];
            self.entrance.serve(step, r.truck);
            let lane = &mut self.lanes[i];
            lane.pending.pop_front();
            // Traffic joins moving if there is already enough braking room.
            lane.bodies.push_back(Body {
                pose: Pose {
                    slot: r.slot,
                    lane: LANES[i],
                    front: length(r.truck),
                    speed: top_speed(r.truck).min(safe_speed(room)),
                },
                truck: r.truck,
            });
        }
    }

    fn reserve_exit(&mut self, step: u64) {
        // Nearest unreserved rear first. Break ties with the original slot.
        // A stopped vehicle gets priority over approaching traffic.
        let candidate = self
            .lanes
            .iter()
            .enumerate()
            .filter(|(_, lane)| !lane.reserved)
            .filter_map(|(i, lane)| {
                let lead = lane.bodies.front()?;
                Some((lead.remaining(), lead.pose.slot, i, lead))
            })
            .min_by_key(|&(room, slot, _, _)| (room, slot));
        let Some((room, _, i, lead)) = candidate else {
            return;
        };
        // An unimpeded lead can book its exact rear-clearance step just
        // before braking becomes necessary. The path ahead remains empty,
        // so this reservation cannot slip. Others brake to the last mm.
        let at = if room == 1 {
            step
        } else if lead.pose.speed == top_speed(lead.truck) && room <= stop_distance(lead.pose.speed)
        {
            step + u64::from(((room - 1) / lead.pose.speed).cast_unsigned())
        } else {
            return;
        };
        if self.exit.open(at) {
            self.exit.serve(at, lead.truck);
            self.lanes[i].reserved = true;
        }
    }

    pub(super) fn step(
        &mut self,
        second: u32,
        substep: u8,
        poses: &mut Vec<Pose>,
    ) -> Result<Counts, String> {
        let step = u64::from(second) * 12 + u64::from(substep);
        if substep == 0 {
            while let Some(r) = self.requests.get(self.requested) {
                if r.second > second {
                    break;
                }
                if r.second < second {
                    return Err(format!("Missed peak departure at slot {}", r.slot));
                }
                let i = usize::try_from(r.slot % 5).map_err(|_| "Invalid peak lane")?;
                self.lanes[i].pending.push_back(self.requested);
                self.requested += 1;
            }
        }
        self.admit(step);
        self.reserve_exit(step);
        let mut counts = Counts {
            requested: self.requested,
            ..Counts::default()
        };
        for lane in &mut self.lanes {
            counts.offmap += lane.pending.len();
            if lane.reserved
                && lane
                    .bodies
                    .front()
                    .is_some_and(|lead| lead.remaining() <= lead.pose.speed.max(1))
            {
                lane.bodies.pop_front();
                lane.reserved = false;
                self.arrived += 1;
            }
            counts.active += lane.bodies.len();
            let mut limit = None;
            for body in &mut lane.bodies {
                if limit.is_none() && lane.reserved {
                    body.pose.front += body.pose.speed;
                } else {
                    body.advance(limit);
                }
                limit = Some(body.clearance());
                if body.pose.speed == 0 {
                    counts.waiting += 1;
                    counts.exit_queue += usize::from(body.pose.front >= EXIT_START);
                }
                poses.push(body.pose);
            }
        }
        counts.arrived = self.arrived;
        counts.waiting += counts.offmap;
        Ok(counts)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn request(slot: u32, truck: bool) -> DemandEvent {
        DemandEvent {
            slot,
            second: 10_800,
            direction: "west",
            truck,
            vehicle: String::new(),
            driver: String::new(),
        }
    }

    #[test]
    fn brake_envelope_is_tight_at_every_millimetre() {
        for room in 0..=stop_distance(CAR_SPEED) {
            let v = safe_speed(room);
            assert!(stop_distance(v) <= room && stop_distance(v + 1) > room);
        }
    }

    #[test]
    fn service_carries_fractions_but_never_idle_credit() {
        for rate in [6_500, 7_500, 10_800, 12_000] {
            let mut meter = Meter::new(rate);
            let mut units = 0_u64;
            for i in 0..1_000 {
                let due = 1_000 + (units * 43_200).div_ceil(rate);
                if i != 0 {
                    assert!(!meter.open(due - 1));
                }
                assert!(meter.open(due));
                let truck = i % 7 == 0;
                meter.serve(due, truck);
                units += if truck { 2 } else { 1 };
            }
            meter.serve(50_000, false);
            assert!(!meter.open(50_001));
        }
    }

    #[test]
    fn a_free_exit_preserves_speed_until_the_rear_clears() -> Result<(), String> {
        for truck in [false, true] {
            let requests = [request(87, truck)];
            let mut road = Road::new(&requests, true)?;
            let mut poses = Vec::new();
            let speed = top_speed(truck);
            let mut rear = 0;
            for s in 10_800..11_800 {
                for sub in 0..12 {
                    poses.clear();
                    let sample = road.step(s, sub, &mut poses)?;
                    rear += speed;
                    if rear >= END {
                        assert!(poses.is_empty());
                        assert_eq!(sample.arrived, 1);
                        break;
                    }
                    assert_eq!(poses.len(), 1);
                    assert_eq!(poses[0].speed, speed);
                    assert_eq!(poses[0].front - length(truck), rear);
                }
                if rear >= END {
                    break;
                }
            }
            assert_eq!(road.arrived, 1);
        }
        Ok(())
    }

    #[test]
    fn mixed_burst_keeps_spacing_and_drains_through_one_meter() -> Result<(), String> {
        let requests: Vec<_> = (0..64).map(|i| request(i, i % 11 == 0)).collect();
        let mut road = Road::new(&requests, true)?;
        let mut poses = Vec::new();
        let mut previous: [Option<Pose>; 64] = [None; 64];
        let mut arrived = 0;
        let mut last_exit = None;
        let mut queued = false;
        for s in 10_800..11_800 {
            for sub in 0..12 {
                poses.clear();
                let c = road.step(s, sub, &mut poses)?;
                assert_eq!(c.requested, c.offmap + c.active + c.arrived);
                assert_eq!(c.active, poses.len());
                assert_eq!(
                    c.waiting,
                    c.offmap + poses.iter().filter(|p| p.speed == 0).count()
                );
                queued |= c.exit_queue > 0;
                if c.arrived > arrived {
                    assert_eq!(c.arrived, arrived + 1);
                    let step = s * 12 + u32::from(sub);
                    if let Some(last) = last_exit {
                        assert!(step - last >= 43_200 / 6_500);
                    }
                    last_exit = Some(step);
                    arrived += 1;
                }
                let mut limit = [i32::MAX; 5];
                for &p in &poses {
                    let i = usize::try_from(p.slot).map_err(|_| "Invalid slot")?;
                    let truck = requests[i].truck;
                    assert_eq!(u32::from(p.lane), p.slot % 5 + 1);
                    let lane = usize::from(p.lane - 1);
                    assert!(p.front <= limit[lane]);
                    assert!(p.front - length(truck) < END);
                    limit[lane] = p.front - length(truck) - GAP;
                    if let Some(old) = previous[i] {
                        assert_eq!(p.front - old.front, p.speed);
                        let accel = if truck { 10 } else { 18 };
                        assert!((-BRAKE..=accel).contains(&(p.speed - old.speed)));
                    }
                    previous[i] = Some(p);
                }
            }
        }
        assert!(queued);
        assert_eq!(arrived, requests.len());
        Ok(())
    }

    #[test]
    fn rejects_mixed_or_out_of_order_sources() {
        assert!(Road::new(&[request(0, false)], false).is_err());
        assert!(Road::new(&[request(5, true), request(5, false)], true).is_err());
        assert!(Road::new(&[request(6, false), request(4, false)], true).is_err());
    }
}
