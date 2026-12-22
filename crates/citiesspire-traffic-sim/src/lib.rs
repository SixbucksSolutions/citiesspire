//! Deterministic traffic simulation of individual vehicles on a road network.
//!
//! Describe the roads as a [`RoadNetwork`], start a [`SimulationRun`] on it
//! with a seed, then submit [`VehicleTrip`]s and advance the clock, in any
//! order. The caller decides who travels and when. The run decides when it is
//! safe to enter.
#![forbid(unsafe_code)]

pub mod admission;
mod draw;
pub mod motion;
pub mod network;
mod roads;
pub mod run;
pub mod traffic;
pub use citiesspire_id::{LinkId, NetworkId, NodeId, RunId, TravelerId, VehicleId};
pub use citiesspire_traffic_trip::{Endpoint, TripKey, TripProposal, VehicleTrip};
pub use network::{Connection, Lane, Link, Node, RoadNetwork};
pub use run::{Checkpoint, Gate, LaneRef, Movement, Passing, RunRules, SimulationRun, Submission};
