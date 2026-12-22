//! Every kind of thing the engine identifies, with the prefix people read.
//!
//! Each kind is an empty enum: a type that has no values. It is only a label
//! that lets the compiler tell a [`VehicleId`] from a [`NodeId`].
use crate::{Id, Kind};

/// A vehicle, for as long as the simulated world remembers it.
pub enum Vehicle {}
impl Kind for Vehicle {
    const PREFIX: &'static str = "vehicle";
}
pub type VehicleId = Id<Vehicle>;

/// A person who travels. Driving is a role that a person has on a trip.
pub enum Traveler {}
impl Kind for Traveler {
    const PREFIX: &'static str = "citizen";
}
pub type TravelerId = Id<Traveler>;

/// A place where links start, end or meet.
pub enum Node {}
impl Kind for Node {
    const PREFIX: &'static str = "node";
}
pub type NodeId = Id<Node>;

/// One stretch of road in one direction.
pub enum Link {}
impl Kind for Link {
    const PREFIX: &'static str = "link";
}
pub type LinkId = Id<Link>;

/// A whole road network. The ID stands for its exact contents.
pub enum Network {}
impl Kind for Network {
    const PREFIX: &'static str = "network";
}
pub type NetworkId = Id<Network>;

/// One execution of a simulation.
pub enum Run {}
impl Kind for Run {
    const PREFIX: &'static str = "run";
    const RECORDING: bool = true;
}
pub type RunId = Id<Run>;

/// A sitting in which someone or something starts runs.
pub enum Session {}
impl Kind for Session {
    const PREFIX: &'static str = "session";
    const RECORDING: bool = true;
}
pub type SessionId = Id<Session>;
