use super::{passing::CHANGE, *};
use crate::motion::BRAKE;

type Test = Result<(), Box<dyn std::error::Error>>;

fn lane(length_mm: i32) -> LaneSpec {
    LaneSpec {
        length_mm,
        beside: vec![],
        exit_gate: None,
    }
}

fn body(number: u32, front: i32, speed: i32, route: usize, leg: u8) -> Body {
    Body {
        number,
        front,
        speed,
        route,
        leg,
        truck: false,
    }
}

/// Lanes 0 and 1 both lead into lane 2, which leads into lane 3.
fn merge() -> Result<Traffic, String> {
    let map = LaneMap::new(
        vec![lane(200_000); 4],
        &[(0, 2), (1, 2), (2, 3)],
        vec![3, 2, 0, 1],
    )?;
    let mut road = Traffic::new(Arc::new(map), &[])?;
    assert_eq!(road.add_route(&[0, 2, 3])?, 0);
    assert_eq!(road.add_route(&[1, 2, 3])?, 1);
    Ok(road)
}

#[test]
fn merge_breaks_ties_by_number_and_keeps_the_slower_winners_grant() -> Test {
    let mut road = merge()?;
    // The higher number is faster and soon draws closer.
    road.lanes[0].bodies.push_back(body(1, 190_000, 100, 0, 0));
    road.lanes[1].bodies.push_back(body(6, 190_000, 700, 1, 0));
    let (mut poses, mut events) = (vec![], vec![]);
    for step in 0..100 {
        poses.clear();
        road.step(step, None, &mut poses, &mut events)?;
        if events.is_empty() {
            assert_eq!(road.lanes[2].grant, Some(0));
        }
        if events.len() == 2 {
            let queue = &road.lanes[2].bodies;
            assert!(queue[1].front <= queue[0].clearance());
            break;
        }
    }
    assert_eq!(events, [Event::Transfer(1, 2), Event::Transfer(6, 2)]);
    Ok(())
}

#[test]
fn follower_does_not_restart_early_where_one_lane_continues() -> Test {
    let mut road = merge()?;
    // Only lane 2 leads into lane 3, so the queue is continuous across it.
    let start = 200_000 - 100;
    road.lanes[2].bodies.push_back(body(6, start, 0, 0, 1));
    road.lanes[3]
        .bodies
        .push_back(body(1, length(false) + GAP + 500, 0, 0, 2));
    let mut poses = vec![];
    road.reserve(0);
    let map = Arc::clone(&road.map);
    road.move_lane(&map, 2, &mut poses, &mut vec![]);
    assert_eq!(poses[0].front, start);
    Ok(())
}

#[test]
fn a_free_exit_never_slows_the_lead_and_a_gate_meters_departures() -> Test {
    for gate in [None, Some(0)] {
        let map = LaneMap::new(
            vec![
                lane(100_000),
                LaneSpec {
                    exit_gate: gate,
                    ..lane(100_000)
                },
            ],
            &[(0, 1)],
            vec![1, 0],
        )?;
        // One car per 60 movements through the gate.
        let rates: &[u64] = if gate.is_some() { &[720] } else { &[] };
        let mut road = Traffic::new(Arc::new(map), rates)?;
        road.add_route(&[0, 1])?;
        let (mut poses, mut events) = (vec![], vec![]);
        let (mut next, mut exits) = (0, vec![]);
        for step in 0..2_000 {
            poses.clear();
            events.clear();
            if next < 8 && road.entry_room(0, false) >= 0 {
                road.enter(Vehicle {
                    number: next,
                    truck: false,
                    route: 0,
                })?;
                next += 1;
            }
            road.step(step, None, &mut poses, &mut events)?;
            assert_eq!(poses.len() + road.arrived(), next as usize);
            if gate.is_none()
                && let Some(lead) = poses.iter().find(|p| p.vehicle == 0)
            {
                assert_eq!(lead.speed, top_speed(false));
            }
            exits.extend(events.iter().filter_map(|e| match e {
                Event::Exit(n) => Some((step, *n)),
                _ => None,
            }));
        }
        assert_eq!(
            exits.iter().map(|e| e.1).collect::<Vec<_>>(),
            Vec::from_iter(0..8)
        );
        // The first rear covers 200 m at 1,429 mm per movement either way.
        assert_eq!(exits[0].0, 139);
        let slowest = exits.windows(2).map(|w| w[1].0 - w[0].0).min();
        assert_eq!(slowest.is_some_and(|gap| gap >= 60), gate.is_some());
    }
    Ok(())
}

#[test]
fn entering_needs_room_and_a_known_route() -> Test {
    let mut road = merge()?;
    let car = |number, route| Vehicle {
        number,
        truck: false,
        route,
    };
    assert!(road.enter(car(1, 2)).is_err());
    assert!(road.add_route(&[]).is_err());
    assert!(road.add_route(&[4]).is_err());
    assert!(road.add_route(&[0, 1]).is_err());
    assert!(road.add_route(&[0, 3]).is_err());
    assert_eq!(road.add_route(&[1, 2, 3])?, 1);
    road.enter(car(1, 0))?;
    assert!(road.entry_room(0, false) < 0);
    assert!(road.enter(car(2, 0)).is_err());
    road.enter(car(2, 1))?;
    Ok(())
}

#[test]
fn a_map_rejects_lanes_that_cannot_be_moved_safely() {
    let new = |lanes: Vec<LaneSpec>, connections: &[(usize, usize)], order: &[usize]| {
        LaneMap::new(lanes, connections, order.to_vec())
    };
    let two = || vec![lane(100_000); 2];
    assert!(new(two(), &[(0, 1)], &[1, 0]).is_ok());
    // Upstream first, a loop, and orders that miss, repeat or invent lanes.
    assert!(new(two(), &[(0, 1)], &[0, 1]).is_err());
    assert!(new(two(), &[(0, 1), (1, 0)], &[1, 0]).is_err());
    assert!(new(two(), &[(0, 0)], &[1, 0]).is_err());
    assert!(new(two(), &[(0, 1)], &[1]).is_err());
    assert!(new(two(), &[(0, 1)], &[1, 1]).is_err());
    assert!(new(two(), &[(0, 1)], &[1, 2]).is_err());
    assert!(new(two(), &[(0, 2)], &[1, 0]).is_err());
    assert!(new(two(), &[(0, 1), (0, 1)], &[1, 0]).is_err());
    // A connected lane must hold the longest tail and all stopping room.
    let shortest = length(true) + GAP + stop_distance(top_speed(false)) + 1;
    assert!(new(vec![lane(shortest); 2], &[(0, 1)], &[1, 0]).is_ok());
    assert!(new(vec![lane(shortest - 1); 2], &[(0, 1)], &[1, 0]).is_err());
    assert!(new(vec![lane(shortest - 1); 2], &[], &[1, 0]).is_ok());
    assert!(new(vec![lane(length(true) - 1)], &[], &[0]).is_err());
    // Neighbours must agree about each other and match in length.
    for (a, b, left, right) in [
        (100_000, 100_000, vec![1], vec![]),
        (100_000, 90_000, vec![1], vec![0]),
        (100_000, 100_000, vec![0], vec![]),
        (100_000, 100_000, vec![2], vec![]),
    ] {
        let spec = |length_mm, beside| LaneSpec {
            beside,
            ..lane(length_mm)
        };
        assert!(new(vec![spec(a, left), spec(b, right)], &[], &[1, 0]).is_err());
    }
}

// Two links of five lanes. Lane i of the first leads to lane i + 5.
const LENGTH: i32 = 3_040_000;
const CAR: u32 = 15;
const TRUCK: u32 = 10;
const FOLLOWER: u32 = 6;
const X: i32 = 200_000;

fn deck() -> Result<Traffic, String> {
    let lanes = (0..10)
        .map(|i| LaneSpec {
            beside: (0..10)
                .filter(|j| i / 5 == j / 5 && usize::abs_diff(i, *j) == 1)
                .collect(),
            ..lane(LENGTH)
        })
        .collect();
    let connections: Vec<_> = (0..5).map(|i| (i, i + 5)).collect();
    let map = LaneMap::new(lanes, &connections, (0..10).rev().collect())?;
    let mut road = Traffic::new(Arc::new(map), &[])?;
    for i in 0..5 {
        assert_eq!(road.add_route(&[i, i + 5])?, i);
    }
    Ok(road)
}

fn place(road: &mut Traffic, number: u32, truck: bool, front: i32, speed: i32) -> usize {
    let lane = number as usize % 5;
    road.lanes[lane].bodies.push_back(Body {
        truck,
        ..body(number, front, speed, lane, 0)
    });
    lane
}

fn slow_truck_ahead() -> Result<(Traffic, usize, usize), String> {
    let mut road = deck()?;
    let home = place(&mut road, TRUCK, true, X + 34_000, top_speed(true));
    assert_eq!(place(&mut road, CAR, false, X, top_speed(true)), home);
    let speed = top_speed(false);
    let rear = X - length(false) - GAP - stop_distance(speed);
    let away = place(&mut road, FOLLOWER, false, rear, speed);
    Ok((road, home, away))
}

#[test]
fn no_pass_without_permission_a_safe_gap_or_something_to_gain() -> Test {
    let anyone = |_| true;
    let (mut road, home, away) = slow_truck_ahead()?;
    assert_eq!(road.opportunities(0, &anyone).len(), 1);
    assert!(road.opportunities(0, &|n| n != CAR).is_empty());
    road.lanes[away].bodies[0].front += 1;
    assert!(road.opportunities(0, &anyone).is_empty());
    road.lanes[away].bodies[0].front = X + 10_000;
    assert!(road.opportunities(0, &anyone).is_empty());
    // Moving outward would fit, but a stopped car blocks completion.
    road.lanes[away].bodies[0].front = X + 300_000;
    road.lanes[away].bodies[0].speed = 0;
    assert!(road.opportunities(0, &anyone).is_empty());
    road.lanes[away].bodies.clear();
    road.lanes[home].bodies[0].truck = false;
    assert!(road.opportunities(0, &anyone).is_empty());
    road.lanes[home].bodies[0].truck = true;
    road.lanes[home].bodies[1].truck = true;
    assert!(road.opportunities(0, &anyone).is_empty());
    road.lanes[home].bodies[1].truck = false;
    for body in &mut road.lanes[home].bodies {
        body.front += LENGTH - X - 500_000;
    }
    assert!(road.opportunities(0, &anyone).is_empty());
    Ok(())
}

#[test]
fn competing_gaps_resolve_by_number_with_disjoint_passes_allowed() -> Test {
    let (mut road, home, away) = slow_truck_ahead()?;
    for number in [2, 4] {
        place(&mut road, number, true, X + 34_000, top_speed(true));
        place(&mut road, number + 5, false, X, top_speed(true));
    }
    road.pass(0, Some(&|_| true))?;
    let changes = road.lane_changes();
    assert_eq!(changes.len(), 2);
    assert_eq!((changes[0].vehicle, changes[0].to), (7, away));
    assert_eq!(changes[1].vehicle, 9);
    assert_ne!(changes[1].to, away);
    assert!(!road.lanes[home].locked);
    Ok(())
}

fn play(may_pass: Option<&dyn Fn(u32) -> bool>) -> Result<Vec<Pose>, Box<dyn std::error::Error>> {
    let (mut road, home, away) = slow_truck_ahead()?;
    let mut history = Vec::new();
    let mut poses = Vec::new();
    let mut events = Vec::new();
    let mut changes = Vec::new();
    let mut held = None;
    let mut last_speed = [top_speed(true), top_speed(true), top_speed(false)];
    let mut braking = false;
    for step in 0..2_400 {
        poses.clear();
        let stopped = road.step(step, may_pass, &mut poses, &mut events)?;
        assert_eq!((poses.len(), stopped, road.arrived()), (3, 0, 0));
        for &change in road.lane_changes() {
            assert_eq!(change.vehicle, CAR);
            held = change.start.then_some(change.to);
            changes.push((step, change));
        }
        let pose = |number| {
            poses
                .iter()
                .copied()
                .find(|p| p.vehicle == number)
                .ok_or("Missing pose")
        };
        let (car, truck, behind) = (pose(CAR)?, pose(TRUCK)?, pose(FOLLOWER)?);
        for (speed, p) in last_speed.iter_mut().zip([car, truck, behind]) {
            let accel = if p.vehicle == TRUCK { 10 } else { 18 };
            assert!((-BRAKE..=accel).contains(&(p.speed - *speed)));
            *speed = p.speed;
        }
        if let Some(extra) = held {
            assert_ne!(car.lane, extra);
            assert!(car.speed.pow(2) + 100 * 100 <= top_speed(false).pow(2));
            assert_eq!(road.lanes[extra].hold.and_then(|h| h.leader), Some(CAR));
        }
        if car.lane == home || held == Some(home) {
            if car.front < truck.front {
                assert!(truck.front - length(true) - car.front >= GAP);
            } else {
                assert!(car.front - length(false) - truck.front >= GAP);
            }
        }
        if car.lane == away || held == Some(away) {
            assert!(car.front - length(false) - behind.front >= GAP);
            braking |= behind.speed < top_speed(false);
        }
        if let Some(p) = road.passes().first() {
            assert_eq!(car.lane, if step < p.start + CHANGE { home } else { away });
            assert_eq!((truck.lane, truck.speed), (home, top_speed(true)));
        }
        history.extend_from_slice(&poses);
        if events.iter().any(|e| matches!(e, Event::Transfer(CAR, _))) {
            assert_eq!(car.lane, home + 5);
            assert!(road.passes().is_empty());
            assert!(
                road.lanes
                    .iter()
                    .all(|l| !l.locked && l.hold.is_none() && l.changing.is_none())
            );
            if may_pass.is_some_and(|f| f(CAR)) {
                assert!(braking);
                let expected = [(home, away), (away, home)].map(|(from, to)| {
                    [true, false].map(|start| LaneChange {
                        vehicle: CAR,
                        from,
                        to,
                        start,
                    })
                });
                assert_eq!(
                    changes.iter().map(|c| c.1).collect::<Vec<_>>(),
                    expected.concat()
                );
                for pair in changes.chunks(2) {
                    assert_eq!(pair[1].0 - pair[0].0, CHANGE);
                }
            } else {
                assert!(changes.is_empty());
            }
            return Ok(history);
        }
    }
    Err("Did not resume the assigned route".into())
}

#[test]
fn a_pass_occupies_both_lanes_brakes_the_follower_and_replays() -> Test {
    let nobody = play(None)?;
    let passing = play(Some(&|_| true))?;
    assert_ne!(passing, nobody);
    assert_eq!(nobody, play(Some(&|n| n != CAR))?);
    assert_eq!(passing, play(Some(&|n| n == CAR))?);
    Ok(())
}

#[test]
fn watching_explains_a_vehicle_without_changing_the_road() -> Test {
    let mut plain = merge()?;
    let mut watched = merge()?;
    watched.watch(2);
    let (mut a, mut b) = ((vec![], vec![]), (vec![], vec![]));
    let mut story = vec![];
    for step in 0..900 {
        for road in [&mut plain, &mut watched] {
            for (number, route) in [(1, 0), (2, 1), (3, 0)] {
                if step == u64::from(number) * 40 {
                    road.enter(Vehicle {
                        number,
                        truck: number == 1,
                        route,
                    })?;
                }
            }
        }
        plain.step(step, None, &mut a.0, &mut a.1)?;
        watched.step(step, None, &mut b.0, &mut b.1)?;
        if let Some(row) = watched.decision() {
            assert_eq!(row.vehicle, 2);
            let pose = b.0.iter().rev().take(3).find(|p| p.vehicle == 2);
            if let Some((_, lane, front, speed)) = row.after {
                assert_eq!(
                    pose.map(|p| (p.lane, p.front, p.speed)),
                    Some((lane, front, speed))
                );
            }
            if story.last() != Some(&row.event) {
                story.push(row.event);
            }
        } else {
            assert_eq!(watched.awaited().is_some(), step < 80);
        }
    }
    assert_eq!(a, b);
    assert_eq!(
        story,
        [
            "admit", "move", "transfer", "move", "transfer", "move", "exit"
        ]
    );
    Ok(())
}
