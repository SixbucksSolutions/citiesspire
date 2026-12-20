//! Short lane-two receiver on the validated eastbound crossing.
use serde_json::{Value, json};

pub(super) const START: u32 = 1280;
pub(super) const STOP: u32 = START - 1;
pub(super) const GATE: u32 = 1355;
pub(super) const CAPACITY: usize = 3;

pub(super) fn occupies(front: f64, length: f64) -> bool {
    front >= f64::from(START) && front - length < f64::from(GATE)
}

pub(super) fn setup(release: usize) -> Value {
    json!({"lane":2,"start":START,"gate":GATE,"capacity":CAPACITY,"release":release,"stop":STOP})
}

/// Like the other crossing summaries, report from the rounded public poses.
/// Rows are already sorted by stable slot, independent of movement order.
pub(super) fn measure(rows: &[Value], prior: &mut Vec<usize>, open: bool) -> Result<Value, String> {
    let mut slots = Vec::new();
    let mut deck_queue = 0;
    let mut leader: Option<(f64, usize)> = None;
    for row in rows {
        if !row["lanes"]
            .as_array()
            .ok_or("Missing occupied lanes")?
            .iter()
            .any(|n| *n == 2)
        {
            continue;
        }
        let x = row["x"].as_f64().ok_or("Missing front")?;
        let length = row["length"].as_f64().ok_or("Missing length")?;
        let stopped = row["stopped"] == true;
        if occupies(x, length) {
            let slot = super::number(&row["slot"])?;
            slots.push(slot);
            if stopped && leader.is_none_or(|(front, _)| x > front) {
                leader = Some((x, slot));
            }
        } else if stopped && row["segment"] == "deck" {
            deck_queue += 1;
        }
    }
    let free = CAPACITY
        .checked_sub(slots.len())
        .ok_or("Exit capacity exceeded")?;
    let entered: Vec<_> = slots
        .iter()
        .filter(|s| !prior.contains(s))
        .copied()
        .collect();
    let cleared: Vec<_> = prior
        .iter()
        .filter(|s| !slots.contains(s))
        .copied()
        .collect();
    if prior.len() == CAPACITY && !entered.is_empty() {
        return Err("Entry into full exit".into());
    }
    *prior = slots;
    Ok(json!({"open":open,"used":prior.len(),"free":free,
        "leader":leader.map(|(_,slot)| slot),"deck_queue":deck_queue,"entered":entered,"cleared":cleared}))
}
