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

fn body(number: u32, front: i32, speed: i32, route: usize, leg: u16) -> Body {
    Body {
        number,
        front,
        speed,
        route,
        leg,
        truck: false,
        may_pass: false,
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
    // The higher number is faster and soon draws closer. It is also on the
    // lower lane, which must not matter.
    road.lanes[1].bodies.push_back(body(1, 190_000, 100, 1, 0));
    road.lanes[0].bodies.push_back(body(6, 190_000, 700, 0, 0));
    let (mut poses, mut events) = (vec![], vec![]);
    for step in 0..100 {
        poses.clear();
        road.step(step, &mut poses, &mut events)?;
        if events.is_empty() {
            assert_eq!(road.lanes[2].grant, Some(1));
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
                    may_pass: false,
                })?;
                next += 1;
            }
            road.step(step, &mut poses, &mut events)?;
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
        may_pass: false,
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
    assert!(new(vec![lane(i32::MAX / 2)], &[], &[0]).is_err());
    for gate in [1, usize::MAX] {
        let gated = LaneSpec {
            exit_gate: Some(gate),
            ..lane(100_000)
        };
        assert!(new(vec![gated], &[], &[0]).is_err());
    }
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
    let (mut road, home, away) = slow_truck_ahead()?;
    assert_eq!(road.opportunities(0, true).len(), 1);
    assert!(road.opportunities(0, false).is_empty());
    road.lanes[away].bodies[0].front += 1;
    assert!(road.opportunities(0, true).is_empty());
    road.lanes[away].bodies[0].front = X + 10_000;
    assert!(road.opportunities(0, true).is_empty());
    // Moving outward would fit, but a stopped car blocks completion.
    road.lanes[away].bodies[0].front = X + 300_000;
    road.lanes[away].bodies[0].speed = 0;
    assert!(road.opportunities(0, true).is_empty());
    road.lanes[away].bodies.clear();
    road.lanes[home].bodies[0].truck = false;
    assert!(road.opportunities(0, true).is_empty());
    road.lanes[home].bodies[0].truck = true;
    road.lanes[home].bodies[1].truck = true;
    assert!(road.opportunities(0, true).is_empty());
    road.lanes[home].bodies[1].truck = false;
    for body in &mut road.lanes[home].bodies {
        body.front += LENGTH - X - 500_000;
    }
    assert!(road.opportunities(0, true).is_empty());
    Ok(())
}

#[test]
fn competing_gaps_resolve_by_number_with_disjoint_passes_allowed() -> Test {
    let (mut road, home, away) = slow_truck_ahead()?;
    for number in [2, 4] {
        place(&mut road, number, true, X + 34_000, top_speed(true));
        place(&mut road, number + 5, false, X, top_speed(true));
    }
    for body in road.lanes.iter_mut().flat_map(|l| &mut l.bodies) {
        body.may_pass = true;
    }
    road.pass(0)?;
    let changes = road.lane_changes();
    assert_eq!(changes.len(), 2);
    assert_eq!((changes[0].vehicle, changes[0].to), (7, away));
    assert_eq!(changes[1].vehicle, 9);
    assert_ne!(changes[1].to, away);
    assert!(!road.lanes[home].locked);
    Ok(())
}

fn play(may_pass: &dyn Fn(u32) -> bool) -> Result<Vec<Pose>, Box<dyn std::error::Error>> {
    let (mut road, home, away) = slow_truck_ahead()?;
    for body in road.lanes.iter_mut().flat_map(|l| &mut l.bodies) {
        body.may_pass = may_pass(body.number);
    }
    road.passers = 3;
    let mut history = Vec::new();
    let mut poses = Vec::new();
    let mut events = Vec::new();
    let mut changes = Vec::new();
    let mut held = None;
    let mut last_speed = [top_speed(true), top_speed(true), top_speed(false)];
    let mut braking = false;
    for step in 0..2_400 {
        poses.clear();
        let stopped = road.step(step, &mut poses, &mut events)?;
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
            if may_pass(CAR) {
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
    let nobody = play(&|_| false)?;
    let passing = play(&|_| true)?;
    assert_ne!(passing, nobody);
    assert_eq!(nobody, play(&|n| n != CAR)?);
    assert_eq!(passing, play(&|n| n == CAR)?);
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
                        may_pass: false,
                    })?;
                }
            }
        }
        plain.step(step, &mut a.0, &mut a.1)?;
        watched.step(step, &mut b.0, &mut b.1)?;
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

/// Lane 0 leads to a jammed lane 1. Some vehicles leave at the end of lane 0.
fn overhang(gate: Option<usize>) -> Result<Traffic, String> {
    let map = LaneMap::new(
        vec![
            LaneSpec {
                exit_gate: gate,
                ..lane(100_000)
            },
            lane(45_000),
        ],
        &[(0, 1)],
        vec![1, 0],
    )?;
    let mut road = Traffic::new(Arc::new(map), if gate.is_some() { &[43_200] } else { &[] })?;
    road.add_route(&[0, 1])?;
    road.add_route(&[0])?;
    // A stopped car holds the truck behind it across the boundary.
    road.lanes[1].bodies.push_back(body(1, 9_000, 0, 0, 1));
    road.lanes[1].bodies.push_back(Body {
        truck: true,
        ..body(2, 2_000, 0, 0, 1)
    });
    road.lanes[0].crossing = Some((1, 2));
    Ok(road)
}

#[test]
fn leaving_early_waits_for_a_truck_that_still_overhangs_the_lane() -> Test {
    for gate in [None, Some(0)] {
        let mut road = overhang(gate)?;
        road.lanes[0].bodies.push_back(body(3, 60_000, 1_000, 1, 0));
        let (mut poses, mut events) = (vec![], vec![]);
        let mut waited = false;
        for step in 0..400 {
            poses.clear();
            // Hold the truck where it is for a while.
            if step < 100 {
                road.lanes[1].bodies[0].front = 9_000;
                road.lanes[1].bodies[0].speed = 0;
            }
            road.step(step, &mut poses, &mut events)?;
            let at = |n| poses.iter().find(|p| p.vehicle == n);
            if let (Some(car), Some(truck)) = (at(3), at(2))
                && car.lane == 0
            {
                let rear = 100_000 + truck.front - length(true);
                assert!(rear >= 100_000 || car.front <= rear - GAP, "Step {step}");
                waited |= car.speed == 0;
            }
        }
        assert!(waited);
        assert!(events.contains(&Event::Exit(3)));
    }
    Ok(())
}

#[test]
fn an_overhanging_tail_leaves_less_room_to_enter() -> Test {
    let map = LaneMap::new(vec![lane(42_000); 2], &[(0, 1)], vec![1, 0])?;
    let mut road = Traffic::new(Arc::new(map), &[])?;
    road.add_route(&[0, 1])?;
    let clear = road.entry_room(0, false);
    road.lanes[1].bodies.push_back(Body {
        truck: true,
        ..body(1, 1_000, 0, 0, 1)
    });
    road.lanes[0].crossing = Some((1, 1));
    assert_eq!(
        road.entry_room(0, false),
        42_000 + 1_000 - 12_000 - GAP - 4_500
    );
    assert!(road.entry_room(0, false) < clear);
    Ok(())
}

#[test]
fn space_promised_to_a_crossing_vehicle_is_not_given_away() -> Test {
    let mut road = merge()?;
    let start = road.add_route(&[2, 3])?;
    let joining = Vehicle {
        number: 9,
        truck: false,
        route: start,
        may_pass: false,
    };
    road.lanes[0]
        .bodies
        .push_back(body(1, 190_000, top_speed(false), 0, 0));
    let (mut poses, mut events) = (vec![], vec![]);
    road.step(0, &mut poses, &mut events)?;
    assert_eq!(road.lanes[2].grant, Some(0));
    assert!(road.entry_room(2, false) < 0 && road.enter(joining).is_err());
    let mut speed = top_speed(false);
    let mut step = 1;
    while road.enter(joining).is_err() {
        poses.clear();
        road.step(step, &mut poses, &mut events)?;
        // The car that was promised the space never has to brake.
        assert!(poses[0].speed >= speed);
        speed = poses[0].speed;
        step += 1;
        assert!(step < 100);
    }
    assert_eq!(events, [Event::Transfer(1, 2)]);
    Ok(())
}

#[test]
fn gates_break_ties_by_number_charge_trucks_double_and_stand_alone() -> Test {
    let gated = |gate| LaneSpec {
        exit_gate: Some(gate),
        ..lane(100_000)
    };
    // Lanes 0 and 1 share a gate. Lane 2 has its own.
    let map = LaneMap::new(vec![gated(0), gated(0), gated(1)], &[], vec![0, 1, 2])?;
    let mut road = Traffic::new(Arc::new(map), &[720, 43_200])?;
    for i in 0..3 {
        road.add_route(&[i])?;
    }
    // The lower number is on the higher lane, and it is a truck.
    road.lanes[1].bodies.push_back(Body {
        truck: true,
        ..body(1, 112_000 - 1, 0, 1, 0)
    });
    road.lanes[0]
        .bodies
        .push_back(body(2, 104_500 - 1, 0, 0, 0));
    road.lanes[0].bodies.push_back(body(3, 90_000, 0, 0, 0));
    road.lanes[2]
        .bodies
        .push_back(body(4, 104_500 - 1, 0, 2, 0));
    let (mut poses, mut exits) = (vec![], vec![]);
    for step in 0..600 {
        let mut events = vec![];
        poses.clear();
        road.step(step, &mut poses, &mut events)?;
        exits.extend(events.into_iter().map(|e| (step, e)));
    }
    // 720 cars an hour is one per 60 movements, and the truck uses two.
    assert_eq!(
        exits,
        [
            (0, Event::Exit(1)),
            (0, Event::Exit(4)),
            (120, Event::Exit(2)),
            (180, Event::Exit(3))
        ]
    );
    Ok(())
}

#[test]
fn movements_are_consecutive_and_drivers_look_once_a_second() -> Test {
    let mut road = merge()?;
    road.step(5, &mut vec![], &mut vec![])?;
    assert!(road.step(5, &mut vec![], &mut vec![]).is_err());
    assert!(road.step(7, &mut vec![], &mut vec![]).is_err());
    road.step(6, &mut vec![], &mut vec![])?;

    let (mut road, _, _) = slow_truck_ahead()?;
    road.lanes[0].bodies[1].may_pass = true;
    road.passers = 1;
    for step in 1..12 {
        road.pass(step)?;
        assert!(road.passes().is_empty());
    }
    road.pass(12)?;
    assert_eq!(road.passes().len(), 1);
    Ok(())
}

#[test]
fn a_vehicle_already_on_the_road_can_be_watched() -> Test {
    let mut road = merge()?;
    road.lanes[0].bodies.push_back(body(7, 50_000, 500, 0, 0));
    road.watch(7);
    assert_eq!(road.awaited(), None);
    road.step(0, &mut vec![], &mut vec![])?;
    assert_eq!(
        road.decision().map(|d| (d.vehicle, d.event)),
        Some((7, "move"))
    );
    Ok(())
}
