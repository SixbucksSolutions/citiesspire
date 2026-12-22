use super::*;
use crate::day::demand;
use citiesspire_traffic_sim::motion::{BRAKE, GAP, length, top_speed};
use citiesspire_traffic_sim::{TravelerId, VehicleId};

type Test = Result<(), String>;

/// A trip with valid identities, since the run checks them.
pub(in crate::day) fn event(side: usize, slot: u32, second: u32, truck: bool) -> DemandEvent {
    let direction = workday::DIRECTIONS[side];
    let name = format!("{direction}.{slot}");
    DemandEvent {
        slot,
        second,
        direction,
        truck,
        vehicle: VehicleId::named("test", &name),
        driver: TravelerId::named("test", &name),
    }
}

fn events(side: usize, count: u32) -> Vec<DemandEvent> {
    (0..count).map(|i| event(side, i, 0, i % 7 == 0)).collect()
}

fn nets() -> Result<[Network; 2], String> {
    crate::day::networks()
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
fn the_deck_is_three_five_lane_links_each_way() -> Test {
    let nets = nets()?;
    let roads = road_network(&nets)?;
    for side in workday::DIRECTIONS {
        for (part, meters) in [(1, 3_040), (2, 1_120), (3, 3_040)] {
            let key = format!("{side}.deck.part.{part}");
            let link = roads.links().iter().find(|l| l.label() == key);
            let link = link.ok_or("Missing deck link")?;
            assert_eq!((link.lanes.len(), link.length_mm), (5, meters * 1_000));
        }
    }
    let lanes: usize = roads.links().iter().map(|l| l.lanes.len()).sum();
    assert_eq!(lanes, 86);
    assert!(
        roads
            .links()
            .iter()
            .all(|l| l.lanes.len() == if l.label().contains(".deck.") { 5 } else { 1 })
    );
    // The two directions share no lane, and each deck lane sits beside the
    // next one of the same part.
    let links = roads.links().iter();
    let names: BTreeMap<_, _> = links.map(|l| (l.id, l.label())).collect();
    for connection in roads.connections() {
        let ends = [connection.from_link, connection.to_link];
        let [from, to] = ends.map(|id| names[&id][..4].to_owned());
        assert_eq!(from, to);
    }
    Ok(())
}

/// The run finds each trip's way from its endpoints alone. That gives the
/// original route only if no other way exists.
#[test]
fn every_original_route_is_the_only_way_between_its_ends() -> Test {
    let nets = nets()?;
    let mut ends = BTreeSet::new();
    for net in &nets {
        let mut next = vec![BTreeSet::new(); net.links.len()];
        for edge in net.paths.iter().flat_map(|path| path.windows(2)) {
            next[edge[0]].insert(edge[1]);
        }
        // Extend every way out of each entry until it can go no further.
        let mut open: BTreeSet<Vec<usize>> = net.paths.iter().map(|p| vec![p[0]]).collect();
        let mut ways = BTreeSet::new();
        while let Some(way) = open.pop_first() {
            let onward = &next[way[way.len() - 1]];
            if onward.is_empty() {
                assert!(ends.insert((net.links[way[0]].key.clone(), way[way.len() - 1])));
                ways.insert(way);
            } else {
                open.extend(onward.iter().map(|&to| [&way[..], &[to]].concat()));
            }
        }
        assert_eq!(ways, net.paths.iter().cloned().collect());
    }
    assert_eq!(ends.len(), 37);
    Ok(())
}

#[test]
fn a_lone_driver_cruises_and_clears_on_the_exact_step() -> Test {
    let nets = nets()?;
    let roads = road_network(&nets)?;
    for (side, truck) in [(0, false), (0, true), (1, false), (1, true)] {
        let mut trips = [vec![], vec![]];
        trips[side].push(event(side, 0, 0, truck));
        let net = &nets[side];
        let path = &net.paths[net.route(0)];
        let distance: i32 = path.iter().map(|&link| net.links[link].length).sum();
        let mut crossing = Crossing::new(&roads, &nets, &trips, Policy::Mandatory)?;
        let mut out = <[Batch; 2]>::default();
        let speed = top_speed(truck);
        let mut rear = 0;
        let mut seen = vec![];
        'trip: for _ in 0..1_000 {
            crossing.second(&mut out, 2)?;
            for sub in 0..STEPS {
                seen.extend_from_slice(out[side].events(sub));
                rear += speed;
                let poses = out[side].poses(sub);
                if rear >= distance {
                    assert_eq!(out[side].counts[sub].arrived, 1);
                    assert!(poses.is_empty());
                    break 'trip;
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
        }
        let mut expected = vec![Event::Admit(0)];
        expected.extend(path[1..].iter().map(|&i| Event::Transfer(0, i)));
        expected.push(Event::Exit(0));
        assert_eq!(seen, expected);
        assert!(out[1 - side].bodies.is_empty());
    }
    Ok(())
}

#[test]
fn congested_turns_protect_rears_and_drain_every_path() -> Test {
    // Deliberately short storage to force spillback in a small test.
    let mut nets = nets()?;
    for link in nets.iter_mut().flat_map(|net| &mut net.links) {
        link.length = 45_000;
    }
    let roads = road_network(&nets)?;
    let trips = [events(0, 350), events(1, 350)];
    let mut crossing = Crossing::new(&roads, &nets, &trips, Policy::Mandatory)?;
    let mut out = <[Batch; 2]>::default();
    let mut previous = [vec![None::<Pose>; 350], vec![None; 350]];
    let mut crossed = nets.each_ref().map(|net| vec![false; net.links.len()]);
    let mut queued_upstream = [false; 2];
    for _ in 0..600 {
        crossing.second(&mut out, 1)?;
        for sub in 0..STEPS {
            for side in 0..2 {
                let (net, trips) = (&nets[side], &trips[side]);
                let (c, poses) = (out[side].counts[sub], out[side].poses(sub));
                assert_eq!(c.requested, trips.len());
                assert_eq!(c.active + c.offmap + c.arrived, trips.len());
                assert_eq!(c.active, poses.len());
                let stopped = poses.iter().filter(|p| p.speed == 0).count();
                assert_eq!(c.waiting, c.offmap + stopped);
                let mut fronts = vec![Vec::new(); net.links.len()];
                let leg = |p: &Pose| {
                    let path = &net.paths[net.route(p.vehicle)];
                    path.iter().position(|&l| l == p.lane).ok_or("Off route")
                };
                for &p in poses {
                    let i = p.vehicle as usize;
                    let truck = trips[i].truck;
                    let path = &net.paths[net.route(p.vehicle)];
                    let leg = leg(&p)?;
                    crossed[side][p.lane] = true;
                    queued_upstream[side] |= p.speed == 0 && leg + 1 < path.len();
                    if let Some(old) = previous[side][i] {
                        let advance = if old.lane == p.lane {
                            p.front - old.front
                        } else {
                            assert!(leg > 0 && old.lane == path[leg - 1]);
                            p.front + net.links[old.lane].length - old.front
                        };
                        assert_eq!(advance, p.speed);
                        let accel = if truck { 10 } else { 18 };
                        assert!((-BRAKE..=accel).contains(&(p.speed - old.speed)));
                    }
                    previous[side][i] = Some(p);
                    fronts[p.lane].push((p.front, p.vehicle));
                }
                for lane in &mut fronts {
                    lane.sort_unstable_by(|a, b| b.cmp(a));
                    for pair in lane.windows(2) {
                        let truck = trips[pair[0].1 as usize].truck;
                        assert!(pair[1].0 <= pair[0].0 - length(truck) - GAP);
                    }
                }
                // A front already on its next link still protects the lane
                // its rear occupies, across a fork as well.
                for p in poses {
                    let clearance = p.front - length(trips[p.vehicle as usize].truck) - GAP;
                    let leg = leg(p)?;
                    if leg > 0 && clearance < 0 {
                        let source = net.paths[net.route(p.vehicle)][leg - 1];
                        if let Some(&(front, _)) = fronts[source].first() {
                            assert!(front <= net.links[source].length + clearance);
                        }
                    }
                }
            }
        }
        if out.iter().all(|b| b.counts[STEPS - 1].arrived == 350) {
            break;
        }
    }
    assert_eq!(queued_upstream, [true; 2]);
    assert!(crossed.iter().flatten().all(|&seen| seen));
    assert!(out.iter().all(|b| b.counts[STEPS - 1].arrived == 350));
    Ok(())
}

#[test]
fn rejects_bad_source_order_and_sections_too_short_to_brake() -> Test {
    let mut nets = nets()?;
    let new = |nets: &[Network; 2], trips: [Vec<DemandEvent>; 2]| {
        let roads = road_network(nets)?;
        Crossing::new(&roads, nets, &trips, Policy::Mandatory).map(|_| ())
    };
    new(&nets, [events(0, 2), events(1, 2)])?;
    assert!(new(&nets, [events(1, 2), vec![]]).is_err());
    let mut late = events(0, 2);
    late[0].second = 1;
    assert!(new(&nets, [late, vec![]]).is_err());
    let mut gap = events(0, 2);
    gap[1].slot = 2;
    assert!(new(&nets, [gap, vec![]]).is_err());
    let first = nets[0].paths[0][0];
    nets[0].links[first].length = 13_000;
    assert!(new(&nets, [vec![], vec![]]).is_err());
    Ok(())
}

#[test]
fn a_trip_the_run_refuses_stops_the_study() -> Test {
    let nets = nets()?;
    let roads = road_network(&nets)?;
    // The run would refuse the second trip only when it comes due.
    let mut twins = vec![event(0, 0, 0, false), event(0, 1, 30, false)];
    twins[1].driver = twins[0].driver;
    let trips = [twins, vec![]];
    let error = Crossing::new(&roads, &nets, &trips, Policy::Mandatory).err();
    assert!(error.is_some_and(|e| e.contains("same vehicle or driver")));

    // Close the way out of the first trip's entrance.
    let trips = [events(0, 1), vec![]];
    let entrance = &nets[0].links[nets[0].paths[nets[0].route(0)][0]].key;
    let open = roads.connections().iter();
    let open = open
        .filter(|c| c.from_link != LinkId::named(MAP, entrance))
        .copied()
        .collect();
    let roads = RoadNetwork::connected(roads.nodes().to_vec(), roads.links().to_vec(), open)?;
    let mut crossing = Crossing::new(&roads, &nets, &trips, Policy::Mandatory)?;
    let error = crossing.second(&mut <[Batch; 2]>::default(), 1);
    assert!(error.is_err_and(|e| e.contains("west.000000") && e.contains("invalid_destination")));
    Ok(())
}

/// Select by departure window, then opportunity time and stable slot, without
/// reading arrivals.
#[test]
#[ignore = "selection-only pilot over the westbound morning"]
fn first_morning_opportunity() -> Test {
    let nets = nets()?;
    let roads = road_network(&nets)?;
    let [west, _] = demand(1, &nets)?;
    let trips = [west, vec![]];
    let mut crossing = Crossing::new(&roads, &nets, &trips, Policy::Mixed)?;
    let mut out = <[Batch; 2]>::default();
    for second in 0..36_000 {
        if second >= 14_400 {
            let mut claimed = BTreeSet::new();
            for p in crossing.run.opportunities() {
                if claimed.contains(&p.home) || claimed.contains(&p.away) {
                    continue;
                }
                let (_, slot) = crossing.slots[p.vehicle as usize];
                let departed = trips[0][slot as usize].second;
                if slot.is_multiple_of(2) {
                    claimed.extend([p.home, p.away]);
                } else if departed >= 14_400 {
                    println!("Selected west {slot} departed {departed} opportunity {second}s");
                    assert_eq!((slot, departed, second), (11_753, 15_383, 16_077));
                    // Given permission, that driver starts the pass right away.
                    let policy = Policy::Toggle(slot);
                    let mut allowed = Crossing::new(&roads, &nets, &trips, policy)?;
                    for _ in 0..=second {
                        allowed.second(&mut out, 1)?;
                    }
                    let first = out[0].lateral[0].iter();
                    assert!(first.into_iter().any(|e| e.vehicle == slot && e.start));
                    return Ok(());
                }
            }
        }
        crossing.second(&mut out, 1)?;
    }
    Err("No qualifying westbound morning pass".into())
}
