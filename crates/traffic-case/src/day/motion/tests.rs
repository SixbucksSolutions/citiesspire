use super::*;
use citiesspire_traffic_sim::motion::{BRAKE, GAP, length, top_speed};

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
fn permission_changes_only_the_selected_west_slot() {
    const CAR: u32 = 15;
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
fn only_deck_lanes_lie_side_by_side() -> Result<(), String> {
    for west in [true, false] {
        let net = Network::new(west)?;
        let map = lane_map(&net)?;
        let mut pairs = 0;
        for (i, lane) in map.lanes().iter().enumerate() {
            for &j in &lane.beside {
                let split = |i: usize| net.links[i].key.split_once(".deck.D");
                let (a, b) = (split(i).ok_or("Not deck")?.1, split(j).ok_or("Not deck")?.1);
                assert_eq!(a[1..], b[1..]);
                assert_eq!(a.as_bytes()[0].abs_diff(b.as_bytes()[0]), 1);
                pairs += 1;
            }
        }
        // Three deck parts, four neighbouring pairs, counted from both sides.
        assert_eq!(pairs, 24);
        let ends = net
            .paths
            .iter()
            .filter_map(|p| p.last())
            .collect::<std::collections::BTreeSet<_>>();
        for (i, lane) in map.lanes().iter().enumerate() {
            assert_eq!(lane.exit_gate.is_some(), ends.contains(&i));
        }
    }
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
                        .take_while(|&&i| i != pose.lane)
                        .map(|&i| net.links[i].length)
                        .sum();
                    assert_eq!(rear, start + pose.front - length(truck));
                }
                if road.traffic.arrived() == 1 {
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
                    let i = p.vehicle as usize;
                    let truck = batch[i].truck;
                    let path = &net.paths[net.route(p.vehicle)];
                    let leg = path
                        .iter()
                        .position(|&l| l == p.lane)
                        .ok_or("Left assigned route")?;
                    crossed[p.lane] = true;
                    queued_upstream |= p.speed == 0 && leg + 1 < path.len();
                    assert!((0..=top_speed(truck)).contains(&p.speed));
                    if let Some(old) = previous[i] {
                        let advance = if old.lane == p.lane {
                            p.front - old.front
                        } else {
                            assert!(leg > 0 && old.lane == path[leg - 1]);
                            p.front + net.links[old.lane].length - old.front
                        };
                        assert_eq!(advance, p.speed);
                        assert!(
                            (-BRAKE..=if truck { 10 } else { 18 }).contains(&(p.speed - old.speed))
                        );
                    }
                    previous[i] = Some(p);
                }
                // Rebuild each lane from the poses. Consecutive vehicles keep
                // their gap. A front already on its next link still protects
                // the lane its rear occupies, across a fork as well.
                let mut fronts = vec![Vec::new(); net.links.len()];
                for p in &poses {
                    fronts[p.lane].push((p.front, p.vehicle));
                }
                for lane in &mut fronts {
                    lane.sort_unstable_by(|a, b| b.cmp(a));
                    for pair in lane.windows(2) {
                        let truck = batch[pair[0].1 as usize].truck;
                        assert!(pair[1].0 <= pair[0].0 - length(truck) - GAP);
                    }
                }
                for p in &poses {
                    let clearance = p.front - length(batch[p.vehicle as usize].truck) - GAP;
                    let path = &net.paths[net.route(p.vehicle)];
                    let leg = path.iter().position(|&l| l == p.lane).ok_or("Off route")?;
                    if leg > 0 && clearance < 0 {
                        let source = path[leg - 1];
                        if let Some(&(front, _)) = fronts[source].first() {
                            assert!(front <= net.links[source].length + clearance);
                        }
                    }
                }
            }
            if road.traffic.arrived() == batch.len() {
                break;
            }
        }
        assert!(queued_upstream);
        assert!(crossed.iter().all(|&seen| seen));
        assert_eq!(road.traffic.arrived(), batch.len());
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
            for p in road
                .traffic
                .opportunities(u64::from(second) * 12, &|_| true)
            {
                if claimed[p.home] || claimed[p.away] {
                    continue;
                }
                if p.vehicle.is_multiple_of(2) {
                    claimed[p.home] = true;
                    claimed[p.away] = true;
                } else if west[p.vehicle as usize].second >= 14_400 {
                    println!(
                        "Selected west {} departed {} opportunity {}s",
                        p.vehicle, west[p.vehicle as usize].second, second
                    );
                    assert_eq!(
                        (p.vehicle, west[p.vehicle as usize].second, second),
                        (11_753, 15_383, 16_077)
                    );
                    road.set_policy(Policy::Toggle(p.vehicle));
                    poses.clear();
                    events.clear();
                    road.step(second, 0, &mut poses, &mut events)?;
                    assert!(
                        road.lane_changes()
                            .iter()
                            .any(|e| e.vehicle == p.vehicle && e.start)
                    );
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
