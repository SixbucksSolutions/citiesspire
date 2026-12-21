//! Standalone reader for versioned CitiesSpire traffic cases.
#![forbid(unsafe_code)]

pub mod day;
pub mod identity;
pub mod input;
pub mod leader;
pub mod merge;
pub mod peak;
pub mod queue;
pub mod stream_compare;
pub mod trace_queue;
pub mod workday;

use serde_json::{Value, json};

/// Exact v1 input contract, including the declared intervention, before admission.
/// No host identifiers, passage of wall time or expected output enters this object.
pub fn initial_state(bytes: &[u8]) -> Result<Value, String> {
    let mut doc = input::parse(bytes)?;
    input::validate(&doc)?;
    identity::regenerate(&mut doc)?;
    let body = &doc["body"];
    let world = body["creation"]["world"].as_str().ok_or("Missing world")?;
    let seed = doc["seed"].as_i64().ok_or("Missing seed")?;
    let inputs = &body["inputs"];
    let requests = inputs
        .get("requests")
        .unwrap_or(&body["creation"]["requests"])
        .as_array()
        .ok_or("Missing requests")?;
    let due: Vec<_> = requests
        .iter()
        .filter(|r| r["created_tick"] == 0 && r["created_substep"] == 0)
        .map(|r| &r["slot"])
        .collect();
    let commands = inputs
        .get("commands")
        .and_then(Value::as_array)
        .map_or(&[][..], Vec::as_slice);
    let mut built = Vec::new();
    let mut links = Vec::new();
    for command in commands.iter().filter(|c| c["after_tick"] == 0) {
        let kind = command
            .get("build")
            .or_else(|| command.get("action"))
            .and_then(Value::as_str)
            .ok_or("Missing build action")?;
        built.push(kind.strip_prefix("build_").unwrap_or(kind));
        if let Some(edges) = command["directed_edges"].as_array() {
            for edge in edges {
                links.push((
                    edge[0].as_str().ok_or("Missing link origin")?,
                    edge[1].as_str().ok_or("Missing link destination")?,
                    edge[2].as_str().ok_or("Missing road class")?,
                ));
            }
        }
    }
    // Match the stock city graph's lexicographic directed-link ordering.
    links.sort_unstable();
    links.dedup();
    let mut segments = body["paths"]["segments"]
        .as_array()
        .cloned()
        .unwrap_or_default();
    for (from, to, class) in links {
        let id = identity::entity_id(seed, world, "segment", &json!([from, to, class]))?;
        segments.push(json!({"from":from,"to":to,"road_class":class,"id":id,
            "type":"segment","created_tick":0,"created_substep":0}));
    }
    let roads = body["creation"]
        .get("roads")
        .cloned()
        .unwrap_or_else(|| json!({}));
    Ok(json!({
        "schema":"citiesspire.case-initial.v1", "case":doc["case"], "seed":seed,
        "model":inputs["model"],"world":world,"units":body["units"],
        "requests":requests,
        "initial":{
            "tick":0,"substep":0,"phase":"before_admission",
            "active":[],"waiting":[],"completed":[],"due_slots":due,
            "built":built,"segments":segments,"roads":roads,
            "pending_commands":commands.iter().filter(|c| c["after_tick"]!=0).collect::<Vec<_>>()
        }
    }))
}

/// A separate observation from Merge lab (step 158), independent of case loading.
/// The merging car occupies lanes 2 and 3 at the same time.
pub fn merge_probe() -> Value {
    let rows = [94.0, 125.0, 73.0, 52.0, 31.0]
        .into_iter()
        .zip(0_i64..)
        .map(|(x, slot)| leader::Row {
            x,
            slot,
            lanes: if slot == 0 { 12 } else { 4 },
        })
        .collect::<Vec<_>>();
    let lookup = |own: usize, lane: u32| {
        let index = leader::nearest_index(&rows, own, rows[own].x, 1 << lane);
        usize::try_from(index)
            .ok()
            .and_then(|i| rows.get(i))
            .map(|row| row.slot)
    };
    json!({"case":"queued_merge","step":158,"car_lane_2":lookup(0,2),
        "car_lane_3":lookup(0,3),"follower_lane_2":lookup(2,2)})
}
