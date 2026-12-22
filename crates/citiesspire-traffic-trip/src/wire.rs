use serde_json::{Value, json};

use crate::{TripKey, TripProposal, VehicleTrip};

fn fields(value: &Value, names: &[&str], label: &str) -> Result<(), String> {
    if value.as_object().is_some_and(|obj| {
        obj.len() == names.len() && names.iter().all(|name| obj.contains_key(*name))
    }) {
        Ok(())
    } else {
        Err(format!(
            "Expected {label} object with fields {}",
            names.join(", ")
        ))
    }
}

fn text(value: &Value, field: &str) -> Result<String, String> {
    value
        .as_str()
        .map(str::to_owned)
        .ok_or_else(|| format!("Expected a string for {field}"))
}

impl TripProposal {
    /// Decode one v1 proposal. Text decoders must reject duplicate members before
    /// constructing the JSON value, which cannot represent duplicate names.
    pub fn from_value(value: &Value) -> Result<Self, String> {
        fields(value, &["version", "source", "key", "trip"], "proposal")?;
        if value["version"].as_u64() != Some(1) {
            return Err("Expected integer proposal version 1".into());
        }
        let trip = &value["trip"];
        fields(
            trip,
            &[
                "origin",
                "destination",
                "vehicle_type",
                "desired_departure_time",
                "vehicle_id",
                "traveler_ids",
            ],
            "trip",
        )?;
        let proposal = Self {
            id: TripKey {
                source: text(&value["source"], "source")?,
                key: text(&value["key"], "key")?,
            },
            trip: VehicleTrip {
                origin: text(&trip["origin"], "origin")?.into(),
                destination: text(&trip["destination"], "destination")?.into(),
                vehicle_type: text(&trip["vehicle_type"], "vehicle_type")?,
                desired_departure_time: trip["desired_departure_time"]
                    .as_u64()
                    .and_then(|n| u32::try_from(n).ok())
                    .ok_or("Expected unsigned 32-bit integer desired_departure_time")?,
                vehicle_id: match &trip["vehicle_id"] {
                    Value::Null => None,
                    id => Some(
                        text(id, "vehicle_id")?
                            .parse()
                            .map_err(|_| "Invalid vehicle_id")?,
                    ),
                },
                traveler_ids: trip["traveler_ids"]
                    .as_array()
                    .ok_or("Expected traveler_ids array")?
                    .iter()
                    .map(|id| {
                        let id = text(id, "traveler_ids")?.parse();
                        id.map_err(|why: String| format!("{why} in traveler_ids"))
                    })
                    .collect::<Result<_, _>>()?,
            },
        };
        proposal.validate()?;
        Ok(proposal)
    }

    /// Encode a proposal as v1. Validate directly constructed proposals before use.
    pub fn to_value(&self) -> Value {
        json!({
            "version": 1,
            "source": self.id.source,
            "key": self.id.key,
            "trip": {
                "origin": self.trip.origin.to_string(),
                "destination": self.trip.destination.to_string(),
                "vehicle_type": self.trip.vehicle_type,
                "desired_departure_time": self.trip.desired_departure_time,
                "vehicle_id": self.trip.vehicle_id,
                "traveler_ids": self.trip.traveler_ids,
            },
        })
    }
}
