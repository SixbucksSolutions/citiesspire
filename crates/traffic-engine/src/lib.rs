//! Deterministic traffic rules for clients supplying individual vehicle trips.
#![forbid(unsafe_code)]

pub mod admission;
pub mod identity;
pub mod motion;
pub mod road;
pub use traffic_trip::{TripKey, TripProposal, VehicleTrip};
