//! Kinds of things that only these studies identify, and a check of the
//! identities in their input files.
use citiesspire_id::kinds::Vehicle;
pub use citiesspire_id::{Id, Kind, RunId, SessionId, TravelerId, VehicleId};
use serde_json::{Value, json};
use std::{fmt, str::FromStr};

/// One lane of one road section.
pub enum Lane {}
impl Kind for Lane {
    const PREFIX: &'static str = "lane";
}
pub type LaneId = Id<Lane>;

/// A road that a player builds.
pub enum Road {}
impl Kind for Road {
    const PREFIX: &'static str = "road";
}
pub type RoadId = Id<Road>;

/// A stretch of road in the first studies. The traffic simulation has links.
pub enum Segment {}
impl Kind for Segment {
    const PREFIX: &'static str = "segment";
}
pub type SegmentId = Id<Segment>;

/// A stretch of road in the bridge inventory. Read these IDs from the
/// inventory. It derives them from `road-segment`, with a hyphen, so
/// [`Id::create`] gives different ones.
pub enum RoadSegment {}
impl Kind for RoadSegment {
    const PREFIX: &'static str = "road_segment";
}
pub type RoadSegmentId = Id<RoadSegment>;

/// Permission to continue from one section to the next.
pub enum Movement {}
impl Kind for Movement {
    const PREFIX: &'static str = "movement";
}
pub type MovementId = Id<Movement>;

/// A saved comparison of two recordings that differ.
pub enum Difference {}
impl Kind for Difference {
    const PREFIX: &'static str = "difference";
    const RECORDING: bool = true;
}
pub type DifferenceId = Id<Difference>;

/// A section of the bridge inventory, which is a single lane or a whole ramp.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum SectionId {
    Lane(LaneId),
    Ramp(RoadSegmentId),
}

impl fmt::Display for SectionId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Lane(id) => id.fmt(f),
            Self::Ramp(id) => id.fmt(f),
        }
    }
}

impl FromStr for SectionId {
    type Err = String;

    fn from_str(text: &str) -> Result<Self, String> {
        let ramp = |_| text.parse().map(Self::Ramp);
        text.parse().map(Self::Lane).or_else(ramp)
    }
}

/// Read an ID from a file.
pub fn read<T: FromStr<Err = String>>(value: &Value) -> Result<T, String> {
    value.as_str().ok_or("Expected an ID as text")?.parse()
}

fn replace<K: Kind>(
    target: &mut Value,
    seed: i64,
    world: &str,
    key: &Value,
    path: &str,
) -> Result<(), String> {
    let generated = Id::<K>::create(seed, world, key)?.to_string();
    if target.as_str() != Some(generated.as_str()) {
        return Err(format!("Identity mismatch at {path}: expected {generated}"));
    }
    *target = Value::String(generated);
    Ok(())
}

/// Recompute every authored identity in a shape-validated v1 case.
pub fn regenerate(doc: &mut Value) -> Result<(), String> {
    let seed = doc["seed"].as_i64().ok_or("Expected integer case seed")?;
    let world = doc["body"]["creation"]["world"]
        .as_str()
        .ok_or("Expected creation world")?
        .to_owned();
    let body = &mut doc["body"];
    if let Some(requests) = body["inputs"]
        .get_mut("requests")
        .and_then(Value::as_array_mut)
    {
        for (index, request) in requests.iter_mut().enumerate() {
            let key = request
                .get("creation_key")
                .unwrap_or(&request["slot"])
                .clone();
            replace::<Vehicle>(
                &mut request["id"],
                seed,
                &world,
                &key,
                &format!("body.inputs.requests[{index}].id"),
            )?;
        }
    }
    for collection in ["requests", "vehicles"] {
        if let Some(rows) = body["creation"]
            .get_mut(collection)
            .and_then(Value::as_array_mut)
        {
            for (index, row) in rows.iter_mut().enumerate() {
                let key = row["key"].clone();
                replace::<Vehicle>(
                    &mut row["id"],
                    seed,
                    &world,
                    &key,
                    &format!("body.creation.{collection}[{index}].id"),
                )?;
            }
        }
    }
    if let Some(roads) = body["creation"]
        .get_mut("roads")
        .and_then(Value::as_object_mut)
    {
        for (name, id) in roads {
            replace::<Road>(
                id,
                seed,
                &world,
                &json!(name),
                &format!("body.creation.roads.{name}"),
            )?;
        }
    }
    if let Some(segments) = body["paths"]
        .get_mut("segments")
        .and_then(Value::as_array_mut)
    {
        for (index, segment) in segments.iter_mut().enumerate() {
            let key = segment
                .get("key")
                .cloned()
                .unwrap_or_else(|| json!([segment["from"], segment["to"], segment["road_class"]]));
            replace::<Segment>(
                &mut segment["id"],
                seed,
                &world,
                &key,
                &format!("body.paths.segments[{index}].id"),
            )?;
            if let Some(lanes) = segment.get_mut("lanes").and_then(Value::as_array_mut) {
                for (lane_index, lane) in lanes.iter_mut().enumerate() {
                    let lane_key = json!([key, lane["lane"]]);
                    replace::<Lane>(
                        &mut lane["id"],
                        seed,
                        &world,
                        &lane_key,
                        &format!("body.paths.segments[{index}].lanes[{lane_index}].id"),
                    )?;
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_reference_ids() -> Result<(), String> {
        assert_eq!(
            SegmentId::create(42, "east_crossing", &json!("approach"))?.to_string(),
            "segment_a0d600b0-baeb-49cf-96fa-a5bd354fc966"
        );
        assert_eq!(
            LaneId::create(42, "east_crossing", &json!(["approach", 1]))?.to_string(),
            "lane_ef09391e-b2e8-4b0a-9138-795ea11f906f"
        );
        Ok(())
    }

    #[test]
    fn a_section_is_a_lane_or_a_ramp() -> Result<(), String> {
        let lane = LaneId::named("map", "a");
        let ramp = RoadSegmentId::named("map", "a");
        assert_eq!(read(&json!(lane)), Ok(SectionId::Lane(lane)));
        assert_eq!(read(&json!(ramp)), Ok(SectionId::Ramp(ramp)));
        assert_eq!(SectionId::Ramp(ramp).to_string(), ramp.to_string());
        let other = SegmentId::named("map", "a");
        assert!(read::<SectionId>(&json!(other)).is_err());
        assert!(read::<SectionId>(&json!(null)).is_err());
        Ok(())
    }

    #[test]
    fn all_fixture_identities_and_mismatch_detection() -> Result<(), String> {
        for source in [
            include_str!("../../../prototypes/milestones/fixtures/v1/queue.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/diversion.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/lane_choice.json"),
            include_str!("../../../prototypes/milestones/fixtures/v1/merge.json"),
        ] {
            let mut document: Value =
                serde_json::from_str(source).map_err(|error| error.to_string())?;
            let original = document.clone();
            regenerate(&mut document)?;
            assert_eq!(document, original);
            let path = if document["case"] == "diversion" {
                "/body/creation/requests/0/id"
            } else {
                "/body/inputs/requests/0/id"
            };
            *document.pointer_mut(path).ok_or("Missing test identity")? = json!("vehicle_wrong");
            assert!(
                regenerate(&mut document).is_err_and(|error| error.contains("Identity mismatch"))
            );
        }
        Ok(())
    }
}
