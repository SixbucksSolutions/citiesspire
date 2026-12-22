//! Deterministic traffic simulation of individual vehicles on a road network.
//!
//! Describe the roads as a [`RoadNetwork`], start a [`SimulationRun`] on it
//! with a seed, then submit [`VehicleTrip`]s and advance the clock, in any
//! order. The caller decides who travels and when. The run decides when it is
//! safe to enter.
#![forbid(unsafe_code)]

pub mod admission;
pub mod identity;
pub mod motion;
pub mod network;
pub mod run;
pub mod traffic;
pub use citiesspire_traffic_trip::{TripKey, TripProposal, VehicleTrip};
pub use network::{Lane, Link, Node, RoadNetwork};
pub use run::{Checkpoint, RunRules, SimulationRun, Submission};
