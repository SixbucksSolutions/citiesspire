//! Full precision, front-first merge, pass and exit weave.
mod checkpoint;
mod team;
use super::policies::{
    COOLDOWN, LANE_SPACING, OPEN, PATIENCE, ROOM_GAIN, STOP_X, THRESHOLD, WEST_GATE,
    WEST_SLOT_BASE, last_start,
};
use super::receiver::{CAPACITY, GATE, START, STOP, occupies};
use super::{
    Config, Frame, Policy, Pose, route_records,
    routing::{Routing, SLOTS},
};
use crate::leader::{Row, nearest_index};
use serde_json::{Value, json};
pub(super) use team::run_team;

#[derive(Clone, PartialEq)]
struct Body {
    slot: usize,
    lane: u8,
    target: Option<u8>,
    x: f64,
    speed: f64,
    start: f64,
    braking: bool,
    optional: bool,
    last: Option<usize>,
    delayed: usize,
    committed: bool,
}

fn lane_y(cfg: &Config, lane: u8) -> f64 {
    if matches!(cfg.policy, Policy::West { .. }) {
        f64::from(lane - 1) * LANE_SPACING
    } else {
        cfg.lane_y[usize::from(lane - 1)]
    }
}

impl Body {
    fn public_slot(&self, cfg: &Config) -> usize {
        match cfg.policy {
            Policy::Diversion => SLOTS[self.slot],
            Policy::West { .. } => WEST_SLOT_BASE + self.slot,
            _ => self.slot,
        }
    }

    fn occupies(&self, lane: u8) -> bool {
        self.lane == lane || self.target == Some(lane)
    }

    fn pose(&self, cfg: &Config) -> Pose {
        let mut y = lane_y(cfg, self.lane);
        if let Some(target) = self.target {
            let f = ((self.x - self.start) / cfg.change).clamp(0.0, 1.0);
            y += (lane_y(cfg, target) - y) * f.powi(2) * (3.0 - 2.0 * f);
        }
        Pose {
            slot: self.slot,
            lane: self.lane,
            target: self.target,
            x: self.x,
            y,
            speed: self.speed,
        }
    }
}

fn front_order(cars: &[Body]) -> Vec<usize> {
    let mut order: Vec<_> = (0..cars.len()).collect();
    order.sort_by(|&a, &b| {
        cars[b]
            .x
            .partial_cmp(&cars[a].x)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then(cars[a].slot.cmp(&cars[b].slot))
    });
    order
}

fn leader_rows(cars: &[Body]) -> Vec<Row> {
    cars.iter()
        .map(|c| Row {
            x: c.x,
            // All bounded fixtures assign compact slots, including the 30-car burst.
            slot: i64::try_from(c.slot).unwrap_or(i64::MAX),
            lanes: (1_u64 << c.lane) | c.target.map_or(0, |t| 1_u64 << t),
        })
        .collect()
}

fn room(cfg: &Config, cars: &[Body], rows: &[Row], own: usize, lane: u8) -> f64 {
    let leader = nearest_index(rows, own, cars[own].x, 1_u64 << lane);
    usize::try_from(leader).ok().map_or(10000.0, |i| {
        cars[i].x - cfg.requests[cars[i].slot].length - cars[own].x - cfg.gap
    })
}

fn safe_change(cfg: &Config, cars: &[Body], own: usize, target: u8) -> bool {
    let body = &cars[own];
    cars.iter().enumerate().all(|(i, other)| {
        if i == own || !other.occupies(target) {
            return true;
        }
        let (clearance, speed) = if other.x >= body.x {
            (
                other.x - cfg.requests[other.slot].length - body.x - cfg.gap,
                body.speed,
            )
        } else {
            (
                body.x - cfg.requests[body.slot].length - other.x - cfg.gap,
                other.speed,
            )
        };
        clearance >= speed.powi(2) / (2.0 * cfg.brake) + speed
    })
}

fn neighbor(cars: &[Body], own: usize, lane: u8, ahead: bool) -> Option<&Body> {
    let x = cars[own].x;
    cars.iter()
        .enumerate()
        .filter(|(i, c)| *i != own && c.occupies(lane) && (c.x >= x) == ahead)
        .map(|(_, c)| c)
        .min_by(|a, b| {
            let order = a.x.total_cmp(&b.x);
            (if ahead { order } else { order.reverse() }).then(a.slot.cmp(&b.slot))
        })
}

fn wants_pass(cfg: &Config, cars: &mut [Body], i: usize, step: usize) -> bool {
    let car = &cars[i];
    let r = &cfg.requests[car.slot];
    let target = 3 - car.lane;
    let Some(leader) = neighbor(cars, i, car.lane, true) else {
        cars[i].delayed = 0;
        return false;
    };
    let leader_top = cfg.requests[leader.slot].top;
    if leader_top >= r.top {
        cars[i].delayed = 0;
        return false;
    }
    let target_top = neighbor(cars, i, target, true)
        .map_or(r.top, |front| r.top.min(cfg.requests[front.slot].top));
    let distance = cfg.end - car.x;
    let predicted = distance * (leader_top.recip() - target_top.recip());
    let car = &mut cars[i];
    car.delayed += 1;
    if car.x + cfg.change + r.length >= cfg.end
        || car.delayed < PATIENCE
        || predicted < f64::from(THRESHOLD)
        || car.last.is_some_and(|last| step - last < COOLDOWN)
    {
        return false;
    }
    let lane = car.lane;
    let rows = leader_rows(cars);
    room(cfg, cars, &rows, i, target) > room(cfg, cars, &rows, i, lane) + f64::from(ROOM_GAIN)
}

/// Capture what the driver saw before movement. Keep one definitive
/// cutoff decision so later gaps cannot retroactively change the route.
fn weave_test(
    cfg: &Config,
    cars: &[Body],
    i: usize,
    step: usize,
    eligible: bool,
    safe: bool,
) -> Value {
    let car = &cars[i];
    let front = neighbor(cars, i, 2, true);
    let back = neighbor(cars, i, 2, false);
    let gap = |lead: &Body| lead.x - cfg.requests[lead.slot].length - car.x;
    let needed = |v: f64| cfg.gap + v.powi(2) / (2.0 * cfg.brake) + v;
    // Python records the minimum bumper clearance across leaders, including
    // different-length bodies, independently of the lane-change safety test.
    let following = cars
        .iter()
        .enumerate()
        .filter(|(j, c)| *j != i && c.occupies(1) && c.x >= car.x)
        .map(|(_, c)| gap(c))
        .min_by(f64::total_cmp);
    json!({"step":step,"slot":car.slot,"x":car.x,"speed":car.speed,
        "lanes":[car.lane],"eligible":eligible,"safe":safe,
        "front_slot":front.map(|c|c.slot),"back_slot":back.map(|c|c.slot),
        "front_gap":front.map(gap),"back_gap":back.map(|c|car.x-cfg.requests[car.slot].length-c.x),
        "front_required":needed(car.speed),"back_required":back.map(|c|needed(c.speed)),
        "following_gap":following,
        "decision":if !eligible {"committed_through"} else if safe {"start"}else{"hold"}})
}

fn reserve(
    cfg: &Config,
    cars: &mut [Body],
    yielded: &mut [bool],
    events: &mut Vec<Value>,
    step: usize,
) -> Option<Value> {
    let order = front_order(cars);
    reserve_order(cfg, cars, yielded, events, step, &order)
}

fn reserve_order(
    cfg: &Config,
    cars: &mut [Body],
    yielded: &mut [bool],
    events: &mut Vec<Value>,
    step: usize,
    order: &[usize],
) -> Option<Value> {
    let mut test = None;
    for &i in order {
        if cars[i].target.is_some() || cars[i].committed {
            continue;
        }
        let slot = cars[i].slot;
        let source = cars[i].lane;
        let (target, optional, safe) = if let Policy::West { destination } = cfg.policy {
            if slot != 1 || source == destination || cars[i].x < cfg.merge_start {
                continue;
            }
            (destination, false, safe_change(cfg, cars, i, destination))
        } else if source == 3 {
            if cars[i].x < cfg.merge_start {
                continue;
            }
            (2, false, safe_change(cfg, cars, i, 2))
        } else if slot == 0
            && matches!(cfg.policy, Policy::Weave | Policy::Ring { .. })
            && source == 1
            && cars[i].x >= cfg.merge_end
        {
            let eligible = cars[i].x <= last_start(cfg, &cfg.requests[slot]);
            let safe = safe_change(cfg, cars, i, 2);
            test = Some(weave_test(cfg, cars, i, step, eligible, safe));
            if !eligible {
                cars[i].committed = true;
                continue;
            }
            (2, false, safe)
        } else if slot == 0
            && matches!(cfg.policy, Policy::Passing { enabled: true })
            && wants_pass(cfg, cars, i, step)
        {
            (3 - source, true, safe_change(cfg, cars, i, 3 - source))
        } else {
            continue;
        };
        apply_choice(cfg, &mut cars[i], yielded, events, target, optional, safe);
    }
    test
}

fn apply_choice(
    cfg: &Config,
    car: &mut Body,
    yielded: &mut [bool],
    events: &mut Vec<Value>,
    target: u8,
    optional: bool,
    safe: bool,
) {
    let source = car.lane;
    let slot = car.public_slot(cfg);
    if safe {
        car.target = Some(target);
        car.start = car.x;
        car.optional = optional;
        events.push(json!({"event":"start","slot":slot,"reason":if optional{"optional"}else{"required"},"source":source,"target":target}));
    } else if !yielded[car.slot] && !matches!(cfg.policy, Policy::Weave | Policy::Ring { .. }) {
        yielded[car.slot] = true;
        events.push(json!({"event":"yield","slot":slot,"reason":"gap"}));
    }
}

fn route_choices(
    cfg: &Config,
    cars: &mut [Body],
    yielded: &mut [bool],
    events: &mut Vec<Value>,
    step: usize,
    routes: &mut Routing,
) -> Result<(), String> {
    for i in front_order(cars) {
        let Some(target) = routes.decide(cars[i].pose(cfg), step, events)? else {
            continue;
        };
        if cars[i].target.is_none() && cars[i].lane != target {
            let safe = safe_change(cfg, cars, i, target);
            apply_choice(cfg, &mut cars[i], yielded, events, target, false, safe);
        }
    }
    Ok(())
}

#[cfg(test)]
fn move_bodies(
    cfg: &Config,
    cars: &mut [Body],
    events: &mut Vec<Value>,
    braking: &mut Vec<usize>,
    step: usize,
    routes: Option<&mut Routing>,
) -> Result<Vec<usize>, String> {
    move_with_gate(cfg, cars, events, braking, step, routes, OPEN)
}

fn move_with_gate(
    cfg: &Config,
    cars: &mut [Body],
    events: &mut Vec<Value>,
    braking: &mut Vec<usize>,
    step: usize,
    routes: Option<&mut Routing>,
    open: usize,
) -> Result<Vec<usize>, String> {
    let order = front_order(cars);
    move_order(cfg, cars, events, braking, step, routes, open, &order, None)
}

#[expect(
    clippy::too_many_arguments,
    reason = "Shared ordered movement accepts phase state and explicit dispatch order"
)]
fn move_order(
    cfg: &Config,
    cars: &mut [Body],
    events: &mut Vec<Value>,
    braking: &mut Vec<usize>,
    step: usize,
    mut routes: Option<&mut Routing>,
    open: usize,
    order: &[usize],
    mut exits: Option<&mut Vec<Body>>,
) -> Result<Vec<usize>, String> {
    let mut completed = Vec::new();
    let mut rows = leader_rows(cars);
    // Start-of-step occupancy is retained even when a rear clears later this step.
    let mut receiver_used = cfg.receiver_release.map_or(0, |_| {
        cars.iter()
            .filter(|car| car.occupies(2) && occupies(car.x, cfg.requests[car.slot].length))
            .count()
    });
    for &i in order {
        let public = cars[i].public_slot(cfg);
        // Retire stranded drivers in movement order, after all reservations.
        if routes.as_ref().is_some_and(|r| r.stranded(cars[i].slot)) {
            let car = &mut cars[i];
            events.push(json!({"event":"no_route","slot":public,"at":route_records::vehicle(cfg,&car.pose(cfg))?}));
            completed.push(car.slot);
            car.lane = 0;
            car.target = None;
            rows[i].lanes = 0;
            continue;
        }
        let mut available = room(cfg, cars, &rows, i, cars[i].lane);
        if let Some(target) = cars[i].target {
            available = available.min(room(cfg, cars, &rows, i, target));
        }
        let car = &mut cars[i];
        let request = &cfg.requests[car.slot];
        if !matches!(cfg.policy, Policy::West { .. }) && car.lane == 3 && car.target.is_none() {
            available =
                available.min(cfg.merge_end - cfg.change - request.length - car.x - cfg.gap);
        }
        // In the connected load experiment through traffic must own a
        // downstream admission slot before crossing the stop line.
        if let Policy::Ring { permit } = cfg.policy
            && request.lane == 1
            && car.slot != 0
            && permit != Some(car.slot)
        {
            available = available.min(cfg.end - cfg.gap - car.x);
        }
        if step < open {
            match cfg.policy {
                Policy::Passing { .. } => {
                    available = available.min(f64::from(STOP_X) - car.x);
                }
                Policy::West { .. } => {
                    available = available.min(f64::from(WEST_GATE) - car.x);
                }
                _ => {}
            }
        }
        if let Some(route) = routes.as_ref() {
            available = available.min(route.limit(cfg, car.pose(cfg), step));
        }
        if let Some(release) = cfg.receiver_release
            && car.occupies(2)
        {
            if receiver_used >= CAPACITY && car.x < f64::from(START) {
                available = available.min(f64::from(STOP) - car.x);
            }
            if step < release {
                available = available.min(f64::from(GATE) - car.x);
            }
        }
        let mut speed = request
            .top
            .min(car.speed + cfg.accel)
            .min((cfg.brake.powi(2) + 2.0 * cfg.brake * available.max(0.0)).sqrt() - cfg.brake);
        if speed < cfg.epsilon {
            speed = 0.0;
        }
        let is_braking = speed < car.speed - cfg.braking_delta;
        if is_braking && !car.braking {
            braking.push(car.slot);
            if cfg.policy != Policy::Mandatory {
                events.push(json!({"event":"brake","slot":public}));
            }
        }
        car.braking = is_braking;
        car.speed = speed;
        let mut distance = speed;
        if let Some(target) = car.target {
            let f = (car.x - car.start) / cfg.change;
            let peak = f.max(0.5_f64.min(f + speed / cfg.change));
            let lateral = (lane_y(cfg, target) - lane_y(cfg, car.lane)).abs();
            let slope = if f < 1.0 {
                lateral * 6.0 * peak * (1.0 - peak) / cfg.change
            } else {
                0.0
            };
            distance /= 1.0_f64.hypot(slope);
        }
        let was_upstream = car.x < f64::from(START);
        car.x += distance;
        if cfg.receiver_release.is_some()
            && car.occupies(2)
            && was_upstream
            && car.x >= f64::from(START)
        {
            receiver_used += 1;
        }
        if let Some(target) = car.target
            && car.x - request.length >= car.start + cfg.change
        {
            events.push(json!({"event":"finish","slot":public,"reason":if car.optional{"optional"}else{"required"},"source":car.lane,"target":target}));
            car.last = Some(step);
            car.lane = target;
            car.target = None;
        }
        if let Some(route) = routes.as_mut() {
            route.entered(car.pose(cfg), step, events)?;
        }
        if car.x - request.length >= cfg.end {
            events.push(json!({"event":"complete","slot":public}));
            completed.push(car.slot);
            if let Some(log) = exits.as_deref_mut() {
                log.push(car.clone());
            }
            // Completed bodies must immediately disappear from subsequent room queries.
            car.lane = 0;
            car.target = None;
        }
        rows[i].x = car.x;
        rows[i].lanes = if car.lane == 0 {
            0
        } else {
            (1_u64 << car.lane) | car.target.map_or(0, |t| 1_u64 << t)
        };
    }
    Ok(completed)
}

/// One live approach, shared by the incremental and frame-collecting clients.
pub(super) struct MotionState {
    cars: Vec<Body>,
    pending: Vec<usize>,
    yielded: Vec<bool>,
    pub(super) completed: usize,
}

impl MotionState {
    pub(super) fn new(cfg: &Config) -> Self {
        Self {
            cars: Vec::new(),
            pending: Vec::new(),
            yielded: vec![false; cfg.requests.len()],
            completed: 0,
        }
    }

    fn admit(&mut self, cfg: &Config, step: usize) {
        self.pending.extend(
            cfg.requests
                .iter()
                .filter(|r| r.arrival == step)
                .map(|r| r.slot),
        );
        self.pending.retain(|&slot| {
            let request = &cfg.requests[slot];
            if self
                .cars
                .iter()
                .all(|c| !c.occupies(request.lane) || c.x - cfg.requests[c.slot].length >= cfg.gap)
            {
                self.cars.push(Body {
                    slot,
                    lane: request.lane,
                    target: None,
                    x: 0.0,
                    speed: 0.0,
                    start: 0.0,
                    braking: false,
                    optional: false,
                    last: None,
                    delayed: 0,
                    committed: false,
                });
                false
            } else {
                true
            }
        });
    }

    pub(super) fn advance(
        &mut self,
        cfg: &Config,
        step: usize,
        open: usize,
    ) -> Result<Frame, String> {
        self.step(cfg, step, open, None)
    }

    fn step(
        &mut self,
        cfg: &Config,
        step: usize,
        open: usize,
        mut routes: Option<&mut Routing>,
    ) -> Result<Frame, String> {
        self.admit(cfg, step);
        let mut events = Vec::new();
        let mut braking = Vec::new();
        let test = if let Some(route) = routes.as_deref_mut() {
            route_choices(
                cfg,
                &mut self.cars,
                &mut self.yielded,
                &mut events,
                step,
                route,
            )?;
            None
        } else {
            reserve(cfg, &mut self.cars, &mut self.yielded, &mut events, step)
        };
        self.completed += move_with_gate(
            cfg,
            &mut self.cars,
            &mut events,
            &mut braking,
            step,
            routes,
            open,
        )?
        .len();
        self.cars.retain(|c| c.lane != 0);
        let mut vehicles: Vec<_> = self.cars.iter().map(|c| c.pose(cfg)).collect();
        vehicles.sort_by_key(|p| p.slot);
        Ok(Frame {
            test,
            step,
            vehicles,
            events,
            offmap: self.pending.len(),
            braking,
        })
    }
}

pub(super) fn run(cfg: &Config) -> Result<Vec<Frame>, String> {
    simulate(cfg, None)
}

pub(super) fn simulate(
    cfg: &Config,
    mut routes: Option<&mut Routing>,
) -> Result<Vec<Frame>, String> {
    if routes.is_some() != (cfg.policy == Policy::Diversion) {
        return Err("Mismatched routing policy".into());
    }
    let mut state = MotionState::new(cfg);
    let mut frames = Vec::new();
    for step in 0..cfg.max_steps {
        frames.push(state.step(cfg, step, OPEN, routes.as_deref_mut())?);
        if state.completed == cfg.requests.len() {
            return Ok(frames);
        }
    }
    Err("Merge did not drain within max_steps".into())
}

#[cfg(test)]
mod tests {
    use super::super::Request;
    use super::*;
    use crate::identity::VehicleId;

    fn config() -> Config {
        Config {
            receiver_release: None,
            policy: Policy::Mandatory,
            requests: (0..3)
                .map(|slot| Request {
                    slot,
                    arrival: 0,
                    lane: 3,
                    length: 14.0,
                    top: 3.5,
                    id: VehicleId::named("test", &slot.to_string()),
                    kind: "car".into(),
                })
                .collect(),
            gap: 7.0,
            accel: 0.12,
            brake: 0.32,
            braking_delta: 0.025,
            epsilon: 1e-9,
            change: 72.0,
            merge_start: 55.0,
            merge_end: 350.0,
            end: 1500.0,
            lane_y: [0.0, 24.0, 48.0],
            max_steps: 2401,
        }
    }

    fn body(slot: usize, x: f64, lane: u8) -> Body {
        Body {
            slot,
            lane,
            target: None,
            x,
            speed: 0.0,
            start: 0.0,
            braking: false,
            optional: false,
            last: None,
            delayed: 0,
            committed: false,
        }
    }

    #[test]
    fn receiver_full_at_start_holds_admission_even_when_rear_clears() -> Result<(), String> {
        let mut cfg = config();
        cfg.receiver_release = Some(0);
        let mut request = cfg.requests[0].clone();
        request.slot = 3;
        cfg.requests.push(request);
        let mut cars = vec![
            body(0, 1368.9, 2),
            body(1, 1330.0, 2),
            body(2, 1300.0, 2),
            body(3, 1279.0, 2),
        ];
        let mut events = Vec::new();
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 980, None)?;
        assert!(cars[0].x - 14.0 >= 1355.0);
        assert_eq!(cars[3].x, 1279.0);
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 981, None)?;
        assert!(cars[3].x > 1279.0);
        Ok(())
    }

    #[test]
    fn receiver_gate_opens_at_release_and_leaves_lane_one_unconstrained() -> Result<(), String> {
        let mut cfg = config();
        cfg.receiver_release = Some(980);
        let mut cars = vec![body(0, 1355.0, 2), body(1, 1355.0, 1)];
        let mut events = Vec::new();
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 979, None)?;
        assert_eq!(cars[0].x, 1355.0);
        assert!(cars[1].x > 1355.0);
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 980, None)?;
        assert!(cars[0].x > 1355.0);
        Ok(())
    }

    #[test]
    fn optional_pass_observes_pressure_cooldown_and_rear_safety() {
        let mut cfg = config();
        cfg.requests[1].top = 1.8;
        let mut cars = vec![body(0, 100.0, 2), body(1, 130.0, 2), body(2, 50.0, 1)];
        cars[0].last = Some(10);
        for step in 11..10 + COOLDOWN {
            assert!(!wants_pass(&cfg, &mut cars, 0, step));
        }
        assert!(wants_pass(&cfg, &mut cars, 0, 10 + COOLDOWN));
        cars[2].x = 80.0;
        cfg.policy = Policy::Passing { enabled: true };
        let mut events = Vec::new();
        let mut yielded = [false; 3];
        reserve(&cfg, &mut cars, &mut yielded, &mut events, 51);
        assert_eq!(cars[0].target, None);
        assert_eq!(events[0]["event"], "yield");
        cars[2].x = 50.0;
        reserve(&cfg, &mut cars, &mut yielded, &mut events, 52);
        assert_eq!(cars[0].target, Some(1));
        assert_eq!(events[1]["reason"], "optional");
        let mut other = vec![body(0, 100.0, 2), body(1, 130.0, 2)];
        for step in 0..PATIENCE - 1 {
            assert!(!wants_pass(&cfg, &mut other, 0, step));
        }
        assert!(wants_pass(&cfg, &mut other, 0, PATIENCE - 1));
        other[1].x = 90.0;
        assert!(!wants_pass(&cfg, &mut other, 0, PATIENCE));
        assert_eq!(other[0].delayed, 0);
    }

    #[test]
    fn last_safe_start_and_no_late_retry() -> Result<(), String> {
        let mut cfg = config();
        cfg.policy = Policy::Weave;
        let limit = last_start(&cfg, &cfg.requests[0]);
        let mut events = Vec::new();
        let mut yielded = [false; 3];
        let mut cars = vec![body(0, limit, 1)];
        let accept =
            reserve(&cfg, &mut cars, &mut yielded, &mut events, 0).ok_or("Missing decision")?;
        assert_eq!(accept["decision"], "start");
        assert_eq!(cars[0].target, Some(2));
        let mut cars = vec![body(0, limit.next_up(), 1)];
        let miss =
            reserve(&cfg, &mut cars, &mut yielded, &mut events, 0).ok_or("Missing cutoff")?;
        assert_eq!(miss["safe"], true);
        assert_eq!(miss["decision"], "committed_through");
        assert!(reserve(&cfg, &mut cars, &mut yielded, &mut events, 1).is_none());
        assert_eq!(cars[0].target, None);
        Ok(())
    }

    #[test]
    fn nearest_front_and_rear_ties_ignore_storage_order() {
        let mut cars = vec![body(0, 120.0, 1), body(2, 160.0, 2), body(1, 160.0, 2)];
        for (x, ahead) in [(160.0, true), (105.0, false)] {
            cars[1].x = x;
            cars[2].x = x;
            for _ in 0..2 {
                assert_eq!(neighbor(&cars, 0, 2, ahead).map(|b| b.slot), Some(1));
                cars.swap(1, 2);
            }
        }
    }

    #[test]
    fn equal_position_contenders_reserve_by_slot_and_occupy_both_lanes() {
        let cfg = config();
        // A single empty target space can only be reserved by one contender.
        let mut cars = vec![body(1, 60.0, 3), body(0, 60.0, 3)];
        let mut yielded = vec![false; 3];
        let mut events = Vec::new();
        reserve(&cfg, &mut cars, &mut yielded, &mut events, 0);
        assert_eq!(
            events,
            vec![
                json!({"event":"start","slot":0,"reason":"required","source":3,"target":2}),
                json!({"event":"yield","slot":1,"reason":"gap"})
            ]
        );
        assert!(cars[1].occupies(3) && cars[1].occupies(2));
        assert_eq!(cars[0].target, None);
        cars.reverse();
        assert_eq!(front_order(&cars), vec![0, 1]);
    }

    #[test]
    fn only_one_contender_can_take_the_gap_between_two_neighbors() {
        let mut cfg = config();
        cfg.requests[1].kind = "truck".into();
        cfg.requests[1].length = 24.0;
        cfg.requests[1].top = 1.8;
        cfg.requests[2].lane = 2;
        let mut follower = cfg.requests[2].clone();
        follower.slot = 3;
        follower.id = VehicleId::named("test", "3");
        cfg.requests.push(follower);

        // Mainline vehicles bound a 72-unit opening. Both ramp vehicles
        // pass against those neighbors alone. The truck would have just
        // 11 units to the car once it reserves, less than the moving margin.
        let mut car = body(0, 120.0, 3);
        let mut truck = body(1, 95.0, 3);
        car.speed = 1.8;
        truck.speed = 1.8;
        let original = vec![truck, car, body(2, 150.0, 2), body(3, 64.0, 2)];
        for reverse in [false, true] {
            let mut cars = original.clone();
            if reverse {
                cars.reverse();
            }
            for (i, candidate) in cars.iter().enumerate() {
                if candidate.lane == 3 {
                    assert!(safe_change(&cfg, &cars, i, 2));
                }
            }
            let mut events = Vec::new();
            reserve(&cfg, &mut cars, &mut [false; 4], &mut events, 0);
            assert_eq!(events.len(), 2);
            assert_eq!(events[0]["event"], "start");
            assert_eq!(events[0]["slot"], 0);
            assert_eq!(events[1]["event"], "yield");
            assert_eq!(events[1]["slot"], 1);
            assert_eq!(cars.iter().filter(|c| c.target == Some(2)).count(), 1);
        }
    }

    #[test]
    fn safety_includes_exact_stopping_room_for_both_neighbors() {
        let cfg = config();
        let mut cars = vec![body(0, 60.0, 3), body(1, 100.0, 2), body(2, 39.0, 2)];
        assert!(safe_change(&cfg, &cars, 0, 2));
        cars[2].x = 39.0_f64.next_up();
        assert!(!safe_change(&cfg, &cars, 0, 2));
        cars[2].x = 0.0;
        cars[0].speed = 2.0;
        let threshold = 2.0_f64.powi(2) / (2.0 * cfg.brake) + 2.0;
        cars[1].x = cars[0].x + 14.0 + cfg.gap + threshold;
        assert!(safe_change(&cfg, &cars, 0, 2));
        cars[1].x = cars[1].x.next_down();
        assert!(!safe_change(&cfg, &cars, 0, 2));
    }

    #[test]
    fn blocked_ramp_stops_before_end_and_yields_only_once() -> Result<(), String> {
        let cfg = config();
        let stop = cfg.merge_end - cfg.change - 14.0 - cfg.gap;
        let mut cars = vec![body(0, stop, 3), body(1, stop, 2)];
        let mut yielded = vec![false; 3];
        let mut events = Vec::new();
        reserve(&cfg, &mut cars, &mut yielded, &mut events, 0);
        reserve(&cfg, &mut cars, &mut yielded, &mut events, 0);
        assert_eq!(events.len(), 1);
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 0, None)?;
        assert!(cars[0].x <= stop && cars[0].speed.abs() < f64::EPSILON);
        Ok(())
    }

    #[test]
    fn reservation_and_exit_release_only_after_rear_clears() -> Result<(), String> {
        let cfg = config();
        let mut car = body(0, 72.0, 3);
        car.target = Some(2);
        car.start = 0.0;
        let mut cars = vec![car];
        let mut events = Vec::new();
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 0, None)?;
        assert_eq!(cars[0].target, Some(2));
        assert!(events.is_empty());
        cars[0].x = 86.0;
        move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 0, None)?;
        assert_eq!(cars[0].lane, 2);
        assert_eq!(cars[0].target, None);
        cars[0].x = cfg.end;
        assert!(move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 0, None)?.is_empty());
        cars[0].x = cfg.end + 14.0;
        assert_eq!(
            move_bodies(&cfg, &mut cars, &mut events, &mut Vec::new(), 0, None)?,
            vec![0]
        );
        Ok(())
    }
}

#[cfg(test)]
mod run_tests {
    use super::*;

    #[test]
    fn simultaneous_arrivals_wait_offmap_and_replay_in_stable_order() -> Result<(), String> {
        let doc: Value = serde_json::from_slice(include_bytes!(
            "../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))
        .map_err(|e| e.to_string())?;
        let mut cfg = Config::load(&doc)?;
        for request in &mut cfg.requests {
            request.arrival = 0;
            request.lane = 3;
        }
        let first = run(&cfg)?;
        let second = run(&cfg)?;
        assert_eq!(first[0].offmap, cfg.requests.len() - 1);
        assert_eq!(first[0].vehicles.len(), 1);
        assert_eq!(first.len(), second.len());
        for (a, b) in first.iter().zip(&second) {
            assert_eq!(a.events, b.events);
            assert_eq!(a.offmap, b.offmap);
            assert_eq!(a.vehicles.len(), b.vehicles.len());
            for (p, q) in a.vehicles.iter().zip(&b.vehicles) {
                assert_eq!(p.slot, q.slot);
                assert_eq!(p.x.to_bits(), q.x.to_bits());
                assert_eq!(p.y.to_bits(), q.y.to_bits());
                assert_eq!(p.speed.to_bits(), q.speed.to_bits());
            }
            assert!(
                a.vehicles
                    .windows(2)
                    .all(|pair| pair[0].slot < pair[1].slot)
            );
            for p in &a.vehicles {
                for q in &a.vehicles {
                    if p.slot == q.slot || p.x > q.x {
                        continue;
                    }
                    if p.lane == q.lane
                        || p.target == Some(q.lane)
                        || q.target == Some(p.lane)
                        || (p.target.is_some() && p.target == q.target)
                    {
                        assert!(q.x - cfg.requests[q.slot].length - p.x >= cfg.gap - 1e-9);
                    }
                }
            }
        }
        assert!(
            first
                .last()
                .is_some_and(|f| f.vehicles.is_empty() && f.offmap == 0)
        );
        Ok(())
    }
}
