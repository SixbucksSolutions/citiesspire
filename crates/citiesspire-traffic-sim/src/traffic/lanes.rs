//! The lanes vehicles move on, as indices prepared for the movement loop.
use crate::motion::{CAR_SPEED, GAP, length, stop_distance, top_speed};

/// One lane of one link.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LaneSpec {
    pub length_mm: i32,
    /// Lanes of the same link directly to the left or right, which a vehicle
    /// may borrow to pass.
    pub beside: Vec<usize>,
    /// The gate that meters vehicles whose route ends here. Without one they
    /// leave freely as soon as their rear clears the end.
    pub exit_gate: Option<usize>,
}

/// Lanes, the routes through them and the order to move them in. Validated
/// once and read-only afterwards. Every index refers to `lanes`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LaneMap {
    pub(super) lanes: Vec<LaneSpec>,
    pub(super) routes: Vec<Vec<usize>>,
    pub(super) order: Vec<usize>,
    /// Lanes that lead into each lane on some route.
    pub(super) inlets: Vec<Vec<usize>>,
    /// Lanes where some route ends, grouped by exit gate.
    pub(super) exits: Vec<Vec<usize>>,
}

impl LaneMap {
    /// `routes` list lanes from entry to exit. `order` names every lane once,
    /// each after all the lanes it leads to, so space opening downstream is
    /// visible upstream within the same movement. Routes cannot form a loop.
    pub fn new(
        lanes: Vec<LaneSpec>,
        routes: Vec<Vec<usize>>,
        order: Vec<usize>,
    ) -> Result<Self, String> {
        let n = lanes.len();
        let mut rank = vec![None; n];
        for (i, &lane) in order.iter().enumerate() {
            if rank.get_mut(lane).is_none_or(|r| r.replace(i).is_some()) {
                return Err(format!("Lane {lane} is unknown or repeated in the order"));
            }
        }
        if order.len() != n {
            return Err("The order must name every lane".into());
        }
        for (i, lane) in lanes.iter().enumerate() {
            if !(length(true)..=i32::MAX - length(true) - CAR_SPEED).contains(&lane.length_mm) {
                return Err(format!("Lane {i} is too short or too long to simulate"));
            }
            for &j in &lane.beside {
                if j == i
                    || lanes.get(j).is_none_or(|other| {
                        other.length_mm != lane.length_mm || !other.beside.contains(&i)
                    })
                {
                    return Err(format!("Lanes {i} and {j} cannot be side by side"));
                }
            }
        }
        let mut inlets = vec![Vec::new(); n];
        let gates = lanes.iter().filter_map(|l| l.exit_gate).max();
        let mut exits = vec![Vec::new(); gates.map_or(0, |g| g + 1)];
        for (r, route) in routes.iter().enumerate() {
            if route.is_empty() || route.len() > usize::from(u8::MAX) {
                return Err(format!("Route {r} needs 1 to 255 lanes"));
            }
            if route.iter().any(|&lane| lane >= n) {
                return Err(format!("Route {r} uses an unknown lane"));
            }
            for edge in route.windows(2) {
                let (from, to) = (edge[0], edge[1]);
                if rank[to] >= rank[from] {
                    return Err(format!("Lane {from} must move after lane {to}"));
                }
                if !inlets[to].contains(&from) {
                    inlets[to].push(from);
                }
            }
            // One boundary must suffice to hold both the longest tail and all
            // stopping room. This also rules out two crossings in one step.
            let minimum = length(true) + GAP + stop_distance(top_speed(false));
            if route.len() > 1
                && let Some(lane) = route.iter().find(|&&i| lanes[i].length_mm <= minimum)
            {
                return Err(format!("Lane {lane} is too short to brake in"));
            }
            let last = route[route.len() - 1];
            if let Some(gate) = lanes[last].exit_gate
                && !exits[gate].contains(&last)
            {
                exits[gate].push(last);
            }
        }
        Ok(Self {
            lanes,
            routes,
            order,
            inlets,
            exits,
        })
    }

    pub fn lanes(&self) -> &[LaneSpec] {
        &self.lanes
    }

    pub fn routes(&self) -> &[Vec<usize>] {
        &self.routes
    }

    pub(super) fn after(&self, route: usize, leg: u8) -> Option<usize> {
        self.routes[route].get(usize::from(leg) + 1).copied()
    }
}
