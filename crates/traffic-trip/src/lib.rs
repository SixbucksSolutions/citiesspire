//! Portable vehicle trip proposals shared by demand producers and consumers.
#![forbid(unsafe_code)]

use uuid::{Uuid, Variant, Version};

pub mod input;
#[cfg(test)]
mod tests;
mod wire;

/// Stable logical trip identity, ordered by source then key.
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct TripKey {
    pub source: String,
    pub key: String,
}

/// A planned journey. Times count simulation steps from the run's time origin.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct VehicleTrip {
    pub origin: String,
    pub destination: String,
    pub vehicle_type: String,
    pub desired_departure_time: u32,
    /// An existing vehicle, or None to request engine assignment.
    pub vehicle_id: Option<String>,
    pub traveler_ids: Vec<String>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TripProposal {
    pub id: TripKey,
    pub trip: VehicleTrip,
}

pub fn is_token(text: &str) -> bool {
    !text.is_empty()
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
}

fn entity_id(text: &str, prefix: &str) -> bool {
    let Some(suffix) = text.strip_prefix(prefix) else {
        return false;
    };
    Uuid::try_parse(suffix).is_ok_and(|id| {
        id.get_version() == Some(Version::Random)
            && id.get_variant() == Variant::RFC4122
            && id.to_string() == suffix
    })
}

pub fn is_vehicle_id(text: &str) -> bool {
    entity_id(text, "vehicle_")
}

pub fn is_traveler_id(text: &str) -> bool {
    entity_id(text, "citizen_")
}

impl TripProposal {
    /// Check the v1 representation. The engine resolves references, conflicts and admission.
    pub fn validate(&self) -> Result<(), String> {
        for (field, text) in [
            ("source", &self.id.source),
            ("key", &self.id.key),
            ("origin", &self.trip.origin),
            ("destination", &self.trip.destination),
            ("vehicle_type", &self.trip.vehicle_type),
        ] {
            if !is_token(text) {
                return Err(format!("Invalid token for {field}"));
            }
        }
        if self
            .trip
            .vehicle_id
            .as_deref()
            .is_some_and(|id| !is_vehicle_id(id))
        {
            return Err("Invalid vehicle_id".into());
        }
        if !self.trip.traveler_ids.iter().all(|id| is_traveler_id(id)) {
            return Err("Invalid citizen ID in traveler_ids".into());
        }
        Ok(())
    }
}
