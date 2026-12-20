//! Synthetic independent two-lane corridors. Integer toy units, not calibrated physics.
//! One changing body blocks both lanes until it has advanced a full clearance distance.
use crate::store::{Car, Driver, Key, Motion, Store};
use std::cmp::Reverse;
use std::thread;

const WIDTH: usize = 32;
const EXIT: i64 = 7200;
const GAP: i64 = 60;

pub(crate) fn initial(slot: usize, generation: u32) -> Car {
    let truck = (slot + generation as usize).is_multiple_of(7);
    let lane = u8::from(slot % 2 == 1);
    Car {
        key: Key { slot, generation },
        motion: Motion {
            x: i64::try_from(slot % WIDTH).unwrap_or_default() * 200,
            lane,
            target: lane,
            ..Motion::default()
        },
        driver: Driver {
            top: if truck { 65 } else { 110 },
            length: if truck { 185 } else { 100 },
            route: generation ^ u32::try_from(slot).unwrap_or_default(),
        },
    }
}

fn occupies(m: Motion, lane: u8) -> bool {
    m.lane == lane || (m.remaining > 0 && m.target == lane)
}

#[derive(Default, Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub(crate) struct Counts {
    pub exits: usize,
    pub changes: usize,
    pub released: usize,
    pub brakes: usize,
    pub distance: u64,
}
impl Counts {
    pub fn add(&mut self, c: Self) {
        self.exits += c.exits;
        self.changes += c.changes;
        self.released += c.released;
        self.brakes += c.brakes;
        self.distance += c.distance;
    }
}

fn step_group(cars: &mut [Car], tick: usize) -> Counts {
    let mut totals = Counts::default();
    // Global slots group lanes, but storage order cannot determine model order.
    let mut indices = std::array::from_fn::<_, WIDTH, _>(|i| i);
    let order = &mut indices[..cars.len()];
    order.sort_unstable_by_key(|&i| (Reverse(cars[i].motion.x), cars[i].key.slot));
    // The next contender must see a just-granted reservation. Require space
    // behind as well as ahead. No overtaking within a lane during movement.
    for &i in order.iter() {
        let c = cars[i];
        if c.motion.remaining != 0 || !(tick + c.key.slot).is_multiple_of(13) {
            continue;
        }
        let to = 1 - c.motion.lane;
        let clear = cars.iter().all(|o| {
            if !occupies(o.motion, to) {
                return true;
            }
            let (front, back) = if o.motion.x >= c.motion.x {
                (*o, c)
            } else {
                (c, *o)
            };
            front.motion.x - i64::from(front.driver.length) - back.motion.x >= GAP
        });
        if clear {
            cars[i].motion.target = to;
            cars[i].motion.remaining = 250;
            totals.changes += 1;
        }
    }
    // Front-to-back pass. Each lane's nearest rear is updated immediately.
    let mut rear = [i64::MAX; 2];
    for &i in order.iter() {
        let c = &mut cars[i];
        let m = &mut c.motion;
        let mut limit = rear[usize::from(m.lane)];
        if m.remaining > 0 {
            limit = limit.min(rear[usize::from(m.target)]);
        }
        let desired = (m.speed + 9).min(c.driver.top);
        // Close a gate periodically; never push a vehicle backwards.
        if tick % 32 < 9 && m.x <= 4200 {
            limit = limit.min(4200 + GAP);
        }
        let allowed = limit.saturating_sub(GAP).saturating_sub(m.x).max(0);
        let speed = desired.min(i32::try_from(allowed).unwrap_or(i32::MAX));
        if speed < m.speed {
            m.brakes += 1;
            totals.brakes += 1;
        }
        m.speed = speed;
        m.x += i64::from(speed);
        totals.distance += u64::from(speed.unsigned_abs());
        m.remaining = m
            .remaining
            .saturating_sub(u8::try_from(speed).unwrap_or(u8::MAX));
        if m.remaining == 0 && m.target != m.lane {
            m.lane = m.target;
            totals.released += 1;
        }
        let back = m.x - i64::from(c.driver.length);
        if back >= EXIT && m.remaining == 0 {
            totals.exits += 1;
            // Retire after this phase and start a new generation behind the
            // group. A completed body no longer constrains its followers.
            continue;
        }
        rear[usize::from(m.lane)] = back;
        if m.remaining > 0 {
            rear[usize::from(m.target)] = back;
        }
    }
    totals
}

fn advance(cars: &mut [Car], tick: usize) -> Counts {
    let mut totals = Counts::default();
    for batch in cars.chunks_mut(WIDTH) {
        totals.add(step_group(batch, tick));
    }
    totals
}

fn workers(cars: &mut [Car], tick: usize, count: usize) -> Counts {
    if count == 1 {
        return advance(cars, tick);
    }
    let chunk = cars.len().div_ceil(WIDTH).div_ceil(count) * WIDTH;
    thread::scope(|scope| {
        let pending: Vec<_> = cars
            .chunks_mut(chunk)
            .map(|part| scope.spawn(move || advance(part, tick)))
            .collect();
        let mut totals = Counts::default();
        // Reverse completion consumption. Workers share no writable corridor.
        for job in pending.into_iter().rev() {
            totals.add(job.join().unwrap_or_else(|e| std::panic::resume_unwind(e)));
        }
        totals
    })
}

fn renew<S: Store>(store: &mut S, cars: &[Car], tick: usize) {
    for group in cars.chunks(WIDTH) {
        if !group.iter().any(retired) {
            continue;
        }
        let mut entry = group
            .iter()
            .filter(|c| !retired(c))
            .map(|c| c.motion.x - i64::from(c.driver.length))
            .min()
            .unwrap_or(0)
            .min(0);
        for c in group.iter().filter(|c| retired(c)) {
            store.remove(c.key);
            let mut next = initial(c.key.slot, c.key.generation + 1);
            entry -= GAP;
            next.motion.x = entry;
            entry -= i64::from(next.driver.length);
            store.insert(next);
            if (tick + c.key.slot).is_multiple_of(5) {
                store.freight(
                    c.key.slot,
                    Some(crate::store::Freight(u64::from(next.driver.route))),
                );
            }
        }
    }
}
fn retired(c: &Car) -> bool {
    c.motion.remaining == 0 && c.motion.x - i64::from(c.driver.length) >= EXIT
}

/// Both paths use the identical kernel. The keyed path fetches and writes
/// each active vehicle by slot. The bulk path uses native storage traversal.
pub(crate) fn tick<S: Store>(
    store: &mut S,
    cars: &mut [Car],
    step: usize,
    bulk: bool,
    threads: usize,
) -> Counts {
    if bulk {
        store.visit(|car| cars[car.key.slot] = car);
    } else {
        for (slot, c) in cars.iter_mut().enumerate() {
            *c = store.get(slot);
        }
    }
    let totals = workers(cars, step, threads);
    if bulk {
        store.each(|key, motion, _| *motion = cars[key.slot].motion);
    } else {
        for c in cars.iter() {
            store.write(c.key.slot, c.motion);
        }
    }
    if totals.exits != 0 {
        renew(store, cars, step);
    }
    totals
}
