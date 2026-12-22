use super::*;
use crate::{
    LinkId,
    network::{Connection, Lane, Node},
};

const MAP: &str = "town";

type Test = Result<(), Box<dyn std::error::Error>>;

/// Links are (key, from, to, metres, lanes). Connections are
/// (from link, lane, to link, lane).
fn network(
    links: &[(&str, &str, &str, i32, u8)],
    connections: &[(&str, u8, &str, u8)],
) -> Result<RoadNetwork, String> {
    let nodes: BTreeSet<_> = links.iter().flat_map(|l| [l.1, l.2]).collect();
    RoadNetwork::connected(
        nodes
            .into_iter()
            .map(|name| Node::named(MAP, name))
            .collect(),
        links
            .iter()
            .map(|&(key, from, to, metres, lanes)| Link {
                id: LinkId::named(MAP, key),
                name: Some(key.into()),
                from: NodeId::named(MAP, from),
                to: NodeId::named(MAP, to),
                length_mm: metres * 1_000,
                lanes: Lane::numbered(lanes),
            })
            .collect(),
        connections
            .iter()
            .map(|&(from_link, from_lane, to_link, to_lane)| Connection {
                from_link: LinkId::named(MAP, from_link),
                from_lane,
                to_link: LinkId::named(MAP, to_link),
                to_lane,
            })
            .collect(),
    )
}

/// A two-lane road from home that splits: a short way and a long way to work,
/// and an exit to the shop.
fn town() -> Result<RoadNetwork, String> {
    network(
        &[
            ("main", "home", "fork", 200, 2),
            ("short", "fork", "work", 100, 2),
            ("long", "fork", "bend", 100, 1),
            ("last", "bend", "work", 100, 1),
            ("ramp", "fork", "shop", 100, 1),
            ("away", "farm", "market", 300, 1),
        ],
        &[
            ("main", 1, "short", 1),
            ("main", 2, "short", 2),
            ("main", 2, "ramp", 1),
            ("main", 1, "long", 1),
            ("long", 1, "last", 1),
        ],
    )
}

fn names(roads: &Roads<'_>, route: &Route) -> Vec<String> {
    let places = &roads.pieces[route.piece].places;
    route
        .lanes
        .iter()
        .map(|&i| format!("{}.{}", places[i].link.label(), places[i].lane))
        .collect()
}

#[test]
fn unconnected_roads_are_separate_pieces_in_a_fixed_order() -> Test {
    let net = town()?;
    let roads = Roads::new(&net, &[])?;
    let mut pieces: Vec<Vec<_>> = roads
        .pieces
        .iter()
        .map(|p| p.places.iter().map(|q| (q.link.id, q.lane)).collect())
        .collect();
    // IDs fix the order of the lanes, and the first lane places each piece.
    assert!(pieces.iter().all(|lanes| lanes.is_sorted()));
    assert!(pieces.is_sorted());
    pieces.sort_by_key(Vec::len);
    assert_eq!(pieces[0], [(LinkId::named(MAP, "away"), 1)]);
    assert_eq!((pieces.len(), pieces[1].len()), (2, 7));
    Ok(())
}

#[test]
fn trips_take_the_shortest_way_that_reaches_their_destination() -> Test {
    let net = town()?;
    let roads = Roads::new(&net, &[])?;
    let go = |from, to| {
        let [from, to] = [from, to].map(|name| NodeId::named(MAP, name));
        roads.route(from, to, 42, ["people", "a"])
    };
    // Only the second lane of the main road reaches the ramp.
    let shop = go("home", "shop").ok_or("No way to the shop")?;
    assert_eq!(names(&roads, &shop), ["main.2", "ramp.1"]);
    let bend = go("home", "bend").ok_or("No way to the bend")?;
    assert_eq!(names(&roads, &bend), ["main.1", "long.1"]);
    for (from, to) in [
        ("home", "market"),
        ("shop", "home"),
        ("work", "work"),
        ("home", "nowhere"),
        ("nowhere", "work"),
    ] {
        assert_eq!(go(from, to), None, "{from} to {to}");
    }
    Ok(())
}

#[test]
fn equal_lanes_share_the_trips_and_each_choice_stands_alone() -> Test {
    let net = town()?;
    let roads = Roads::new(&net, &[])?;
    let [home, work] = ["home", "work"].map(|name| NodeId::named(MAP, name));
    let choose = |seed, key: u32| {
        let route = roads.route(home, work, seed, ["people", &key.to_string()]);
        route.map(|r| names(&roads, &r)).ok_or("No way to work")
    };
    let mut first = 0;
    let mut moved = 0;
    for key in 0..1_000 {
        let lanes = choose(42, key)?;
        assert!(lanes == ["main.1", "short.1"] || lanes == ["main.2", "short.2"]);
        first += u32::from(lanes[0] == "main.1");
        assert_eq!(lanes, choose(42, key)?);
        moved += u32::from(lanes != choose(43, key)?);
    }
    // Far outside these bounds would mean the draw is not even.
    assert!((420..580).contains(&first), "{first}");
    assert!((420..580).contains(&moved), "{moved}");
    Ok(())
}

#[test]
fn roads_that_loop_are_refused() -> Test {
    let loops = network(
        &[("a", "x", "y", 100, 1), ("b", "y", "x", 100, 1)],
        &[("a", 1, "b", 1), ("b", 1, "a", 1)],
    )?;
    assert!(Roads::new(&loops, &[]).is_err_and(|e| e.contains("loop")));
    // The same street without turning back at either end is fine.
    let street = network(&[("a", "x", "y", 100, 1), ("b", "y", "x", 100, 1)], &[])?;
    assert_eq!(Roads::new(&street, &[])?.pieces.len(), 2);
    Ok(())
}

#[test]
fn connections_must_join_real_lanes_at_a_shared_node() -> Test {
    let links = [
        ("a", "x", "y", 100, 1),
        ("b", "y", "z", 100, 1),
        ("c", "w", "z", 100, 1),
    ];
    let plain = network(&links, &[])?;
    let joined = network(&links, &[("a", 1, "b", 1)])?;
    assert_ne!(plain.id(), joined.id());
    for (bad, reason) in [
        (vec![("a", 2, "b", 1)], "no lane 2"),
        (vec![("a", 1, "d", 1)], "unknown link"),
        (vec![("a", 1, "c", 1)], "meet at a node"),
        (vec![("b", 1, "a", 1)], "meet at a node"),
        (vec![("a", 1, "b", 1), ("a", 1, "b", 1)], "Duplicate"),
    ] {
        let error = network(&links, &bad).expect_err("accepted a bad connection");
        assert!(error.contains(reason), "{error}");
    }
    Ok(())
}

#[test]
fn a_long_corridor_is_one_route() -> Test {
    let links: Vec<_> = (0..300)
        .map(|i| Link {
            id: LinkId::named(MAP, &format!("{i:03}")),
            name: None,
            from: NodeId::named(MAP, &format!("n{i:03}")),
            to: NodeId::named(MAP, &format!("n{:03}", i + 1)),
            length_mm: 50_000,
            lanes: Lane::numbered(1),
        })
        .collect();
    let connections = links
        .windows(2)
        .map(|pair| Connection {
            from_link: pair[0].id,
            from_lane: 1,
            to_link: pair[1].id,
            to_lane: 1,
        })
        .collect();
    let nodes = (0..=300)
        .map(|i| Node::named(MAP, &format!("n{i:03}")))
        .collect();
    let net = RoadNetwork::connected(nodes, links, connections)?;
    let roads = Roads::new(&net, &[])?;
    let [start, end] = ["n000", "n300"].map(|name| NodeId::named(MAP, name));
    let route = roads.route(start, end, 42, ["people", "a"]);
    let route = route.ok_or("No way along the corridor")?;
    assert_eq!(route.lanes.len(), 300);
    let mut road = crate::traffic::Traffic::new(roads.pieces[0].map.clone(), &[])?;
    road.add_route(&route.lanes)?;
    Ok(())
}
