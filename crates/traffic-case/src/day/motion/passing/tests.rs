use super::*;
use crate::{
    day::motion::{Body, Event, Pose},
    peak::motion::BRAKE,
};

const CAR: u32 = 15;
const TRUCK: u32 = 10;
const FOLLOWER: u32 = 6;
const X: i32 = 200_000;

fn place(road: &mut Road<'_>, slot: u32, truck: bool, front: i32, speed: i32) -> usize {
    let link = road.net.paths[road.net.route(slot)][1];
    road.lanes[link].bodies.push_back(Body {
        slot,
        truck,
        front,
        speed,
        leg: 1,
    });
    road.requested += 1;
    link
}

fn scenario(net: &Network) -> Result<(Road<'_>, usize, usize), String> {
    let mut road = Road::new(net, &[], true)?;
    let home = place(&mut road, TRUCK, true, X + 34_000, top_speed(true));
    assert_eq!(place(&mut road, CAR, false, X, top_speed(true)), home);
    let speed = top_speed(false);
    let rear = X - length(false) - GAP - stop_distance(speed);
    let away = place(&mut road, FOLLOWER, false, rear, speed);
    Ok((road, home, away))
}

#[test]
fn permission_changes_only_the_selected_west_slot() {
    for west in [false, true] {
        for slot in 0..100 {
            assert!(Policy::All.allows(west, slot));
            assert!(!Policy::Mandatory.allows(west, slot));
            let mixed = Policy::Mixed.allows(west, slot);
            assert_eq!(mixed, slot % 2 == 0);
            assert_eq!(
                mixed != Policy::Toggle(CAR).allows(west, slot),
                west && slot == CAR
            );
        }
    }
}

#[test]
fn refusal_for_unsafe_rear_front_or_return_and_no_speed_gain() -> Result<(), String> {
    let net = Network::new(true)?;
    let (mut road, home, away) = scenario(&net)?;
    assert_eq!(road.proposals(0, Policy::All).len(), 1);
    assert!(road.proposals(0, Policy::Mixed).is_empty());
    road.lanes[away].bodies[0].front += 1;
    assert!(road.proposals(0, Policy::All).is_empty());
    road.lanes[away].bodies[0].front = X + 10_000;
    assert!(road.proposals(0, Policy::All).is_empty());
    // Moving outward would fit, but a stopped car blocks completion.
    road.lanes[away].bodies[0].front = X + 300_000;
    road.lanes[away].bodies[0].speed = 0;
    assert!(road.proposals(0, Policy::All).is_empty());
    road.lanes[away].bodies.clear();
    road.lanes[home].bodies[0].truck = false;
    assert!(road.proposals(0, Policy::All).is_empty());
    road.lanes[home].bodies[0].truck = true;
    road.lanes[home].bodies[1].truck = true;
    assert!(road.proposals(0, Policy::All).is_empty());
    road.lanes[home].bodies[1].truck = false;
    for body in &mut road.lanes[home].bodies {
        body.front += net.links[home].length - X - 500_000;
    }
    assert!(road.proposals(0, Policy::All).is_empty());
    Ok(())
}

#[test]
fn competing_gaps_resolve_by_slot_with_disjoint_passes_allowed() -> Result<(), String> {
    let net = Network::new(true)?;
    let (mut road, home, away) = scenario(&net)?;
    road.set_policy(Policy::All);
    for slot in [2, 4] {
        place(&mut road, slot, true, X + 34_000, top_speed(true));
        place(&mut road, slot + 5, false, X, top_speed(true));
    }
    road.pass(0)?;
    assert_eq!(road.lane_events.len(), 2);
    assert_eq!(road.lane_events[0].slot, 7);
    assert_eq!(road.lane_events[0].to, away);
    assert_eq!(road.lane_events[1].slot, 9);
    assert_ne!(road.lane_events[1].to, away);
    assert!(!road.lanes[home].locked);
    Ok(())
}

fn run_case(net: &Network, policy: Policy) -> Result<Vec<Pose>, String> {
    let (mut road, home, away) = scenario(net)?;
    road.set_policy(policy);
    let mut history = Vec::new();
    let mut poses = Vec::new();
    let mut events = Vec::new();
    let mut changes = Vec::new();
    let mut held = None;
    let mut last_speed = [top_speed(true), top_speed(true), top_speed(false)];
    let mut braking = false;
    for second in 0..200 {
        for sub in 0..12 {
            poses.clear();
            let counts = road.step(second, sub, &mut poses, &mut events)?;
            assert_eq!((counts.active, counts.waiting, counts.arrived), (3, 0, 0));
            for &change in &road.lane_events {
                assert_eq!(change.slot, CAR);
                held = change.start.then_some(change.to);
                changes.push((second * 12 + u32::from(sub), change));
            }
            let pose = |slot| {
                poses
                    .iter()
                    .copied()
                    .find(|p| p.slot == slot)
                    .ok_or("Missing pose")
            };
            let car = pose(CAR)?;
            let truck = pose(TRUCK)?;
            let behind = pose(FOLLOWER)?;
            for (speed, p) in last_speed.iter_mut().zip([car, truck, behind]) {
                assert!(
                    (-BRAKE..=if p.slot == TRUCK { 10 } else { 18 }).contains(&(p.speed - *speed))
                );
                *speed = p.speed;
            }
            if let Some(extra) = held {
                assert_ne!(car.link, extra);
                assert!(car.speed.pow(2) + 100 * 100 <= top_speed(false).pow(2));
                assert_eq!(road.lanes[extra].hold.and_then(|h| h.leader), Some(CAR));
            }
            if car.link == home || held == Some(home) {
                if car.front < truck.front {
                    assert!(truck.front - length(true) - car.front >= GAP);
                } else {
                    assert!(car.front - length(false) - truck.front >= GAP);
                }
            }
            if car.link == away || held == Some(away) {
                assert!(car.front - length(false) - behind.front >= GAP);
                braking |= behind.speed < top_speed(false);
            }
            if let Some(p) = road.active_passes().first() {
                let step = u64::from(second) * 12 + u64::from(sub);
                assert_eq!(car.link, if step < p.start + CHANGE { home } else { away });
                assert_eq!(truck.link, home);
                assert_eq!(truck.speed, top_speed(true));
            }
            history.extend_from_slice(&poses);
            if events.iter().any(|e| matches!(e, Event::Transfer(CAR, _))) {
                assert_eq!(car.link, net.paths[net.route(CAR)][2]);
                assert!(road.active_passes().is_empty());
                assert!(
                    road.lanes
                        .iter()
                        .all(|l| !l.locked && l.hold.is_none() && l.changing.is_none())
                );
                if policy.allows(true, CAR) {
                    assert!(braking);
                    assert_eq!(changes.len(), 4);
                    for (pair, (from, to)) in changes
                        .as_chunks::<2>()
                        .0
                        .iter()
                        .zip([(home, away), (away, home)])
                    {
                        assert_eq!(pair[1].0 - pair[0].0, 36);
                        assert_eq!(
                            pair[0].1,
                            LaneEvent {
                                slot: CAR,
                                from,
                                to,
                                start: true
                            }
                        );
                        assert_eq!(
                            pair[1].1,
                            LaneEvent {
                                slot: CAR,
                                from,
                                to,
                                start: false
                            }
                        );
                    }
                } else {
                    assert!(changes.is_empty());
                }
                return Ok(history);
            }
        }
    }
    Err("Did not resume the assigned route".into())
}

#[test]
fn simultaneous_occupancy_braking_release_and_replay() -> Result<(), String> {
    let net = Network::new(true)?;
    let fixed = run_case(&net, Policy::Mandatory)?;
    let passing = run_case(&net, Policy::Toggle(CAR))?;
    assert_ne!(passing, fixed);
    assert_eq!(fixed, run_case(&net, Policy::Mixed)?);
    assert_eq!(passing, run_case(&net, Policy::All)?);
    assert_eq!(passing, run_case(&net, Policy::Toggle(CAR))?);
    Ok(())
}

/// Select by departure window, then opportunity time and stable slot,
/// without reading arrivals. The selected case must reproduce in Toggle.
#[test]
#[ignore = "selection-only pilot over the westbound morning"]
fn first_morning_opportunity() -> Result<(), String> {
    let net = Network::new(true)?;
    let [west, _] = crate::day::demand(1, &crate::day::networks()?)?;
    let mut road = Road::new(&net, &west, true)?;
    road.set_policy(Policy::Mixed);
    let mut poses = Vec::new();
    let mut events = Vec::new();
    for second in 0..36_000 {
        if second >= 14_400 {
            let mut claimed = vec![false; net.links.len()];
            for p in road.proposals(u64::from(second) * 12, Policy::All) {
                if claimed[p.home] || claimed[p.away] {
                    continue;
                }
                if p.slot.is_multiple_of(2) {
                    claimed[p.home] = true;
                    claimed[p.away] = true;
                } else if west[p.slot as usize].second >= 14_400 {
                    println!(
                        "Selected west {} departed {} opportunity {}s",
                        p.slot, west[p.slot as usize].second, second
                    );
                    assert_eq!(
                        (p.slot, west[p.slot as usize].second, second),
                        (11_753, 15_383, 16_077)
                    );
                    road.set_policy(Policy::Toggle(p.slot));
                    poses.clear();
                    events.clear();
                    road.step(second, 0, &mut poses, &mut events)?;
                    assert!(road.lane_events.iter().any(|e| e.slot == p.slot && e.start));
                    return Ok(());
                }
            }
        }
        for sub in 0..12 {
            poses.clear();
            events.clear();
            road.step(second, sub, &mut poses, &mut events)?;
        }
    }
    Err("No qualifying westbound morning pass".into())
}
