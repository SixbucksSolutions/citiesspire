use super::*;
use crate::peak::motion::BRAKE;

fn demand_events(west: bool, count: u32) -> Vec<DemandEvent> {
    (0..count)
        .map(|slot| DemandEvent {
            slot,
            second: 0,
            direction: if west { "west" } else { "east" },
            truck: slot % 7 == 0,
            vehicle: String::new(),
            driver: String::new(),
        })
        .collect()
}

#[test]
fn merge_breaks_ties_by_slot_and_keeps_the_slower_winners_grant() -> Result<(), String> {
    let net = Network::new(true)?;
    // Two Oakland approaches to W2. The higher slot soon draws closer.
    let first = &net.paths[net.route(1)];
    let second = &net.paths[net.route(6)];
    assert_ne!(first[0], second[0]);
    assert_eq!(first[1], second[1]);
    let mut road = Road::new(&net, &[], true)?;
    for (slot, link, speed) in [(1, first[0], 100), (6, second[0], 700)] {
        road.lanes[link].bodies.push_back(Body {
            slot,
            truck: false,
            front: net.links[link].length - 10_000,
            speed,
            leg: 0,
        });
    }
    let mut poses = Vec::new();
    let mut events = Vec::new();
    for step in 0..100 {
        road.reserve(step);
        if events.is_empty() {
            assert_eq!(road.lanes[first[1]].grant, Some(first[0]));
        }
        poses.clear();
        for &link in &net.order {
            road.move_lane(link, &mut poses, &mut events);
        }
        if events.len() == 2 {
            let queue = &road.lanes[first[1]].bodies;
            assert!(queue[1].front <= queue[0].clearance());
            break;
        }
    }
    assert_eq!(
        events,
        [Event::Transfer(1, first[1]), Event::Transfer(6, first[1])]
    );
    Ok(())
}

#[test]
fn follower_does_not_restart_early_at_a_straight_seam() -> Result<(), String> {
    let net = Network::new(true)?;
    let path = &net.paths[net.route(1)];
    let (source, target) = (path[1], path[2]);
    let mut road = Road::new(&net, &[], true)?;
    assert_eq!(road.lanes[target].inlets, [source]);
    let car = |slot, front, leg| Body {
        slot,
        front,
        leg,
        speed: 0,
        truck: false,
    };
    let start = net.links[source].length - 100;
    road.lanes[source].bodies.push_back(car(6, start, 1));
    road.lanes[target]
        .bodies
        .push_back(car(1, length(false) + GAP + 500, 2));
    road.reserve(0);
    let mut poses = Vec::new();
    road.move_lane(source, &mut poses, &mut Vec::new());
    assert_eq!(poses[0].front, start);
    Ok(())
}

#[test]
fn free_front_keeps_cruise_and_rear_clears_on_exact_step() -> Result<(), String> {
    for west in [false, true] {
        let net = Network::new(west)?;
        let path = &net.paths[net.route(0)];
        let distance: i32 = path.iter().map(|&link| net.links[link].length).sum();
        for truck in [false, true] {
            let mut batch = demand_events(west, 1);
            batch[0].truck = truck;
            let mut road = Road::new(&net, &batch, west)?;
            let speed = top_speed(truck);
            let mut poses = Vec::new();
            let mut events = Vec::new();
            let mut rear = 0;
            for second in 0..1_000 {
                for sub in 0..12 {
                    poses.clear();
                    let counts = road.step(second, sub, &mut poses, &mut events)?;
                    rear += speed;
                    if rear >= distance {
                        assert_eq!(counts.arrived, 1);
                        assert!(poses.is_empty());
                        break;
                    }
                    let pose = poses.first().ok_or("Missing cruising vehicle")?;
                    assert_eq!(pose.speed, speed);
                    let start: i32 = path
                        .iter()
                        .take_while(|&&i| i != pose.link)
                        .map(|&i| net.links[i].length)
                        .sum();
                    assert_eq!(rear, start + pose.front - length(truck));
                }
                if road.arrived == 1 {
                    break;
                }
            }
            let mut expected = vec![Event::Admit(0)];
            expected.extend(path[1..].iter().map(|&i| Event::Transfer(0, i)));
            expected.push(Event::Exit(0));
            assert_eq!(events, expected);
        }
    }
    Ok(())
}

#[test]
fn congested_turns_protect_rears_and_drain_every_path() -> Result<(), String> {
    for west in [true, false] {
        // Deliberately short storage to force spillback in a small test.
        let mut net = Network::new(west)?;
        for link in &mut net.links {
            link.length = 45_000;
        }
        let batch = demand_events(west, 350);
        let mut road = Road::new(&net, &batch, west)?;
        let mut previous: Vec<Option<Pose>> = vec![None; batch.len()];
        let mut poses = Vec::new();
        let mut events = Vec::new();
        let mut queued_upstream = false;
        let mut crossed = vec![false; net.links.len()];
        for second in 0..600 {
            for sub in 0..12 {
                poses.clear();
                events.clear();
                let c = road.step(second, sub, &mut poses, &mut events)?;
                assert_eq!(c.requested, batch.len());
                assert_eq!(c.active + c.offmap + c.arrived, batch.len());
                assert_eq!(
                    c.waiting,
                    c.offmap + poses.iter().filter(|p| p.speed == 0).count()
                );
                for &p in &poses {
                    let i = p.slot as usize;
                    let truck = batch[i].truck;
                    let path = &net.paths[net.route(p.slot)];
                    let leg = path
                        .iter()
                        .position(|&l| l == p.link)
                        .ok_or("Left assigned route")?;
                    crossed[p.link] = true;
                    queued_upstream |= p.speed == 0 && leg + 1 < path.len();
                    assert!((0..=top_speed(truck)).contains(&p.speed));
                    if let Some(old) = previous[i] {
                        let advance = if old.link == p.link {
                            p.front - old.front
                        } else {
                            assert!(leg > 0 && old.link == path[leg - 1]);
                            p.front + net.links[old.link].length - old.front
                        };
                        assert_eq!(advance, p.speed);
                        assert!(
                            (-BRAKE..=if truck { 10 } else { 18 }).contains(&(p.speed - old.speed))
                        );
                    }
                    previous[i] = Some(p);
                    // The vehicle's front is on its next link. Its occupied
                    // tail must still protect the previous lane across a fork.
                    let clearance = p.front - length(truck) - GAP;
                    if leg > 0 && clearance < 0 {
                        let source = path[leg - 1];
                        if let Some(behind) = road.lanes[source].bodies.front() {
                            assert!(behind.front <= net.links[source].length + clearance);
                        }
                    }
                }
                for lane in &road.lanes {
                    let mut limit = i32::MAX;
                    for b in &lane.bodies {
                        assert!(b.front <= limit);
                        limit = b.clearance();
                    }
                }
            }
            if road.arrived == batch.len() {
                break;
            }
        }
        assert!(queued_upstream);
        assert!(crossed.iter().all(|&seen| seen));
        assert_eq!(road.arrived, batch.len());
    }
    Ok(())
}

#[test]
fn rejects_bad_source_order_and_sections_too_short_to_brake() -> Result<(), String> {
    let mut net = Network::new(true)?;
    let mut batch = demand_events(true, 2);
    assert!(Road::new(&net, &batch, false).is_err());
    batch[0].second = 1;
    assert!(Road::new(&net, &batch, true).is_err());
    net.links[0].length = 10_000;
    assert!(Road::new(&net, &[], true).is_err());
    Ok(())
}
