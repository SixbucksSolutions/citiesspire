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

/// Lanes, which lead to which, and the order to move them in. Validated once
/// and read-only afterwards. Every index refers to `lanes`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LaneMap {
    pub(super) lanes: Vec<LaneSpec>,
    pub(super) order: Vec<usize>,
    /// Lanes that lead into each lane.
    pub(super) inlets: Vec<Vec<usize>>,
    /// Lanes of each exit gate.
    pub(super) exits: Vec<Vec<usize>>,
}

impl LaneMap {
    /// `connections` pair a lane with one it leads to. `order` names every
    /// lane once, each after all the lanes it leads to, so space opening
    /// downstream is visible upstream within the same movement. Lanes
    /// therefore cannot form a loop.
    pub fn new(
        lanes: Vec<LaneSpec>,
        connections: &[(usize, usize)],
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
            // Leave room to add the distance into a following lane.
            if !(length(true)..=i32::MAX / 2 - length(true) - CAR_SPEED).contains(&lane.length_mm) {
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
        if gates.is_some_and(|g| g >= n) {
            return Err("Number exit gates from zero without gaps".into());
        }
        let mut exits = vec![Vec::new(); gates.map_or(0, |g| g + 1)];
        // One boundary must suffice to hold both the longest tail and all
        // stopping room. This also rules out two crossings in one step.
        let minimum = length(true) + GAP + stop_distance(top_speed(false));
        for &(from, to) in connections {
            if from >= n || to >= n {
                return Err(format!("Lane {from} to {to} uses an unknown lane"));
            }
            if rank[to] >= rank[from] {
                return Err(format!("Lane {from} must move after lane {to}"));
            }
            if inlets[to].contains(&from) {
                return Err(format!("Lane {from} to {to} is repeated"));
            }
            inlets[to].push(from);
            if let Some(lane) = [from, to]
                .into_iter()
                .find(|&i| lanes[i].length_mm <= minimum)
            {
                return Err(format!("Lane {lane} is too short to brake in"));
            }
        }
        for (i, lane) in lanes.iter().enumerate() {
            if let Some(gate) = lane.exit_gate {
                exits[gate].push(i);
            }
        }
        Ok(Self {
            lanes,
            order,
            inlets,
            exits,
        })
    }

    pub fn lanes(&self) -> &[LaneSpec] {
        &self.lanes
    }

    pub(crate) fn order(&self) -> &[usize] {
        &self.order
    }

    /// Whether a vehicle on `from` may continue on `to`.
    pub fn leads_to(&self, from: usize, to: usize) -> bool {
        self.inlets.get(to).is_some_and(|i| i.contains(&from))
    }
}
