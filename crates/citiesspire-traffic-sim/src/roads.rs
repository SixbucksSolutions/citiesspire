//! A road network prepared for movement: every lane, split into separate
//! pieces of road that never affect one another, and the way to each
//! destination.
use crate::{
    identity::draw,
    network::{Link, RoadNetwork},
    run::{Gate, gate_of},
    traffic::{LaneMap, LaneSpec},
};
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::Arc,
};

/// One lane of a network, as a vehicle on it would describe it.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Place<'net> {
    pub link: &'net Link,
    pub lane: u8,
}

/// Lanes that can affect one another. Different pieces can move at the same
/// time without changing the result.
#[derive(Clone, Debug)]
pub(crate) struct Piece<'net> {
    pub map: Arc<LaneMap>,
    pub places: Vec<Place<'net>>,
    /// Cars per hour through each exit gate of this piece.
    pub exit_rates: Vec<u64>,
    /// Lanes each lane leads to, in lane order.
    next: Vec<Vec<usize>>,
}

/// The lanes of one trip, all within one piece of road.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Route {
    pub piece: usize,
    pub lanes: Vec<usize>,
}

#[derive(Clone, Debug)]
pub(crate) struct Roads<'net> {
    pub pieces: Vec<Piece<'net>>,
    /// Every link has one lane and its own origin, and none are connected.
    pub simple: bool,
    origins: BTreeMap<&'net str, Vec<(usize, usize)>>,
    destinations: BTreeMap<&'net str, Vec<(usize, usize)>>,
}

impl<'net> Roads<'net> {
    pub fn new(network: &'net RoadNetwork, exit_gates: &[Gate]) -> Result<Self, String> {
        if network.links().is_empty() {
            return Err("A run needs at least one link".into());
        }
        let mut links: Vec<_> = network.links().iter().collect();
        links.sort_by_key(|link| (&link.from, &link.key));
        let places: Vec<_> = links
            .iter()
            .flat_map(|&link| {
                link.lanes.iter().map(move |l| Place {
                    link,
                    lane: l.number,
                })
            })
            .collect();
        let index: BTreeMap<_, _> = places
            .iter()
            .enumerate()
            .map(|(i, p)| ((p.link.key.as_str(), p.lane), i))
            .collect();
        let mut next = vec![Vec::new(); places.len()];
        for c in network.connections() {
            let from = index[&(c.from_link.as_str(), c.from_lane)];
            next[from].push(index[&(c.to_link.as_str(), c.to_lane)]);
        }
        for lanes in &mut next {
            lanes.sort_unstable();
        }

        let ends = links.iter().map(|link| link.to.clone()).collect();
        let gates = gate_of(exit_gates, &ends)?;
        let gate = |i: usize| gates.get(&places[i].link.to).copied();

        // Join lanes that share a link, a connection or an exit gate. The
        // lowest lane of a group names it, which also fixes the order of the
        // pieces.
        let mut group: Vec<_> = (0..places.len()).collect();
        let mut join = |a: usize, b: usize| {
            let (a, b) = (group[a], group[b]);
            for g in &mut group {
                if *g == a.max(b) {
                    *g = a.min(b);
                }
            }
        };
        for i in 0..places.len() {
            if i > 0 && std::ptr::eq(places[i - 1].link, places[i].link) {
                join(i - 1, i);
            }
            for &j in &next[i] {
                join(i, j);
            }
            if let Some(j) = gate(i).and_then(|g| (0..i).find(|&j| gate(j) == Some(g))) {
                join(i, j);
            }
        }
        let names: BTreeSet<_> = group.iter().copied().collect();
        let mut pieces = Vec::with_capacity(names.len());
        let mut origins = BTreeMap::<_, Vec<_>>::new();
        let mut destinations = BTreeMap::<_, Vec<_>>::new();
        let mut local = vec![0; places.len()];
        for (piece, name) in names.into_iter().enumerate() {
            let members: Vec<_> = (0..places.len()).filter(|&i| group[i] == name).collect();
            for (i, &lane) in members.iter().enumerate() {
                local[lane] = i;
                origins
                    .entry(places[lane].link.from.as_str())
                    .or_default()
                    .push((piece, i));
                destinations
                    .entry(places[lane].link.to.as_str())
                    .or_default()
                    .push((piece, i));
            }
            let next: Vec<Vec<_>> = members
                .iter()
                .map(|&lane| next[lane].iter().map(|&to| local[to]).collect())
                .collect();
            let local_gates: BTreeSet<_> = members.iter().filter_map(|&lane| gate(lane)).collect();
            let exits: Vec<_> = members
                .iter()
                .map(|&lane| local_gates.iter().position(|&g| gate(lane) == Some(g)))
                .collect();
            let places: Vec<_> = members.iter().map(|&lane| places[lane]).collect();
            pieces.push(Piece {
                map: Arc::new(lane_map(&places, &next, &exits)?),
                exit_rates: local_gates
                    .iter()
                    .map(|&g| exit_gates[usize::from(g)].cars_per_hour)
                    .collect(),
                places,
                next,
            });
        }
        let simple = network.connections().is_empty()
            && links.iter().all(|link| link.lanes.len() == 1)
            && links.windows(2).all(|pair| pair[0].from != pair[1].from);
        Ok(Self {
            pieces,
            simple,
            origins,
            destinations,
        })
    }

    pub fn origins(&self) -> impl Iterator<Item = &'net str> + '_ {
        self.origins.keys().copied()
    }

    pub fn destinations(&self) -> impl Iterator<Item = &'net str> + '_ {
        self.destinations.keys().copied()
    }

    /// The shortest way from one node to another, or None if no lanes join
    /// them. When several lanes are equally short, a draw keyed by the trip
    /// picks one, so trips spread over the lanes and another trip cannot
    /// change this one's choice.
    pub fn route(
        &self,
        origin: &str,
        destination: &str,
        seed: i64,
        key: [&str; 2],
    ) -> Option<Route> {
        let ends = self.destinations.get(destination)?;
        let mut left = BTreeMap::new();
        let mut starts = Vec::new();
        for &(piece, lane) in self.origins.get(origin)? {
            let left = left
                .entry(piece)
                .or_insert_with(|| self.pieces[piece].distances(piece, ends));
            if let Some(distance) = left[lane] {
                starts.push((distance, piece, lane));
            }
        }
        let shortest = starts.iter().min()?.0;
        starts.retain(|s| s.0 == shortest);
        let mut turn = 0_u32;
        let mut pick = |choices: usize| {
            turn += 1;
            if choices == 1 {
                return 0;
            }
            draw(
                seed,
                "route-choice",
                &[key[0], key[1], &turn.to_string()],
                choices,
            )
        };
        let (_, piece, mut lane) = starts[pick(starts.len())];
        let roads = &self.pieces[piece];
        let left = &left[&piece];
        let mut lanes = vec![lane];
        while let Some(rest) = left[lane]
            .map(|d| d - u64::from(roads.places[lane].link.length_mm.unsigned_abs()))
            .filter(|&rest| rest > 0)
        {
            let choices: Vec<_> = roads.next[lane]
                .iter()
                .copied()
                .filter(|&to| left[to] == Some(rest))
                .collect();
            lane = choices[pick(choices.len())];
            lanes.push(lane);
        }
        Some(Route { piece, lanes })
    }
}

impl Piece<'_> {
    /// Millimetres from the start of each lane to the nearest of `ends`,
    /// which can lie in other pieces as well.
    fn distances(&self, piece: usize, ends: &[(usize, usize)]) -> Vec<Option<u64>> {
        let mut left = vec![None; self.places.len()];
        // Lanes move after everything they lead to, so one pass suffices.
        for &lane in self.map.order() {
            let ahead = if ends.contains(&(piece, lane)) {
                Some(0)
            } else {
                self.next[lane].iter().filter_map(|&to| left[to]).min()
            };
            let length = u64::from(self.places[lane].link.length_mm.unsigned_abs());
            left[lane] = ahead.map(|d| d + length);
        }
        left
    }
}

/// Order lanes so each moves after the lanes it leads to. Take the lowest
/// lane whenever several are ready.
fn lane_map(
    places: &[Place<'_>],
    next: &[Vec<usize>],
    exits: &[Option<usize>],
) -> Result<LaneMap, String> {
    let mut waiting: Vec<_> = next.iter().map(Vec::len).collect();
    let mut ready: BTreeSet<_> = (0..next.len()).filter(|&i| waiting[i] == 0).collect();
    let mut order = Vec::with_capacity(next.len());
    while let Some(lane) = ready.pop_first() {
        order.push(lane);
        for (from, lanes) in next.iter().enumerate() {
            if lanes.contains(&lane) {
                waiting[from] -= 1;
                if waiting[from] == 0 {
                    ready.insert(from);
                }
            }
        }
    }
    if let Some(lane) = waiting.iter().position(|&n| n > 0) {
        return Err(format!(
            "Link {} is part of a loop or leads into one. Runs cannot move traffic around loops yet",
            places[lane].link.key
        ));
    }
    let lanes = places
        .iter()
        .enumerate()
        .map(|(i, place)| LaneSpec {
            length_mm: place.link.length_mm,
            // Lanes of a link are listed together, in number order.
            beside: [i.checked_sub(1), i.checked_add(1)]
                .into_iter()
                .flatten()
                .filter(|&j| {
                    places
                        .get(j)
                        .is_some_and(|p| std::ptr::eq(p.link, place.link))
                })
                .collect(),
            exit_gate: exits[i],
        })
        .collect();
    let connections: Vec<_> = next
        .iter()
        .enumerate()
        .flat_map(|(from, lanes)| lanes.iter().map(move |&to| (from, to)))
        .collect();
    LaneMap::new(lanes, &connections, order)
}

#[cfg(test)]
mod tests;
