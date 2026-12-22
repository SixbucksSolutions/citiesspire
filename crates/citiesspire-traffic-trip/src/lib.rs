//! Portable vehicle trip proposals shared by demand producers and consumers.
#![forbid(unsafe_code)]

mod endpoint;
pub mod input;
#[cfg(test)]
mod tests;
mod wire;

pub use citiesspire_id::{NodeId, TravelerId, VehicleId};
pub use endpoint::Endpoint;

/// Stable logical trip identity, ordered by source then key.
#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct TripKey {
    pub source: String,
    pub key: String,
}

/// A planned journey. Times count simulation steps from the run's time origin.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct VehicleTrip {
    pub origin: Endpoint,
    pub destination: Endpoint,
    pub vehicle_type: String,
    pub desired_departure_time: u32,
    /// An existing vehicle, or None to request engine assignment.
    pub vehicle_id: Option<VehicleId>,
    pub traveler_ids: Vec<TravelerId>,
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

impl TripProposal {
    /// Check the v1 representation. The engine resolves references, conflicts and admission.
    pub fn validate(&self) -> Result<(), String> {
        for (field, text) in [
            ("source", &self.id.source),
            ("key", &self.id.key),
            ("vehicle_type", &self.trip.vehicle_type),
        ] {
            if !is_token(text) {
                return Err(format!("Invalid token for {field}"));
            }
        }
        for (field, end) in [
            ("origin", &self.trip.origin),
            ("destination", &self.trip.destination),
        ] {
            // Written out, a name that reads as an ID would become the ID.
            if let Endpoint::Name(name) = end
                && (!is_token(name) || name.parse::<NodeId>().is_ok())
            {
                return Err(format!("Invalid token for {field}"));
            }
        }
        Ok(())
    }
}
