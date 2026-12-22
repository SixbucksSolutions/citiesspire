//! Identity. Every kind of thing that has one gets its own ID type.
//!
//! In memory an ID is a 16-byte UUID. Wherever a person can see it, it reads
//! as its prefix, an underscore and the UUID, such as
//! `vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e`. The prefix is only for
//! people. It belongs to the type, so no ID stores it and no comparison reads
//! it.
//!
//! To give another kind of thing an identity, declare it with its prefix:
//!
//! ```
//! use citiesspire_id::{Id, Kind};
//!
//! pub enum Building {}
//! impl Kind for Building {
//!     const PREFIX: &str = "building";
//! }
//! pub type BuildingId = Id<Building>;
//!
//! let office = BuildingId::named("downtown", "office");
//! assert!(office.to_string().starts_with("building_"));
//! assert_eq!(size_of::<BuildingId>(), 16);
//! ```
//!
//! An ID of one kind cannot stand in for another:
//!
//! ```compile_fail,E0308
//! use citiesspire_id::{LinkId, NodeId};
//! let end: NodeId = LinkId::named("downtown", "main-street");
//! ```
//!
//! Nor can a recording's ID, which contains the time, enter a simulation, or
//! a simulated thing take one. Both fail to build, though `cargo check` alone
//! does not notice:
//!
//! ```compile_fail,E0080
//! citiesspire_id::RunId::of(b"content");
//! ```
//!
//! ```compile_fail,E0080
//! citiesspire_id::VehicleId::now();
//! ```
//!
//! Memory (#0145): the same ID as text takes 44 bytes plus its bookkeeping.
//! Storing vehicles and travelers this way saves about 130 MiB on the Bay
//! Bridge day, which is 231,000 trips in each of two runs.
#![forbid(unsafe_code)]

pub mod kinds;
mod text;

pub use kinds::{LinkId, NetworkId, NodeId, RunId, SessionId, TravelerId, VehicleId};
use serde_json::{Value, json};
use std::{
    cmp::Ordering,
    hash::{Hash, Hasher},
    marker::PhantomData,
};
use uuid::{Uuid, Variant, Version};

/// A kind of thing that has an identity.
pub trait Kind {
    /// What a person reads before the UUID. Stored once, for the type.
    ///
    /// [`Id::create`] and [`Id::named`] also derive the UUID from it, so
    /// changing a prefix changes every ID of that kind.
    const PREFIX: &'static str;

    /// True for records of when something ran, such as a session. Their IDs
    /// contain the wall-clock time (UUIDv7), so they never enter a simulation.
    /// Everything else uses the UUIDv4 layout.
    const RECORDING: bool = false;
}

/// The identity of one thing of kind `K`. The kind exists only while
/// compiling, and an ID holds nothing but its UUID.
pub struct Id<K> {
    uuid: Uuid,
    kind: PhantomData<K>,
}

impl<K: Kind> Id<K> {
    /// The ID of something a simulation creates. The same world, seed and
    /// creation key always give the same ID, so a replay repeats it.
    ///
    /// The key is a number, some text or a list of either. Python tuples
    /// become lists.
    pub fn create(seed: i64, world: &str, key: &Value) -> Result<Self, String> {
        const {
            assert!(
                !K::RECORDING,
                "A recording's ID contains the time. Use now()"
            )
        }
        fn part(value: &Value) -> bool {
            value.as_i64().is_some()
                || value.as_u64().is_some()
                || value.as_str().is_some_and(|text| !text.is_empty())
        }
        let valid_key = key.as_array().map_or_else(
            || part(key),
            |parts| !parts.is_empty() && parts.iter().all(part),
        );
        if world.trim().is_empty() || !valid_key {
            return Err("Expected a seed, world and stable creation key".into());
        }
        // The first recordings used this shorter form.
        let first_form = K::PREFIX == "vehicle"
            && world == "peninsula"
            && (key.as_i64().is_some() || key.as_u64().is_some());
        let content = if first_form {
            format!("vehicle-id-v1/{seed}/{key}")
        } else {
            json!(["entity-v1", world, seed, K::PREFIX, key]).to_string()
        };
        Ok(Self::of(content.as_bytes()))
    }

    /// An ID for part of a map written by hand. The same map and name always
    /// give the same ID. Use this once, when the part is first added. Save the
    /// ID beside the name before renaming anything.
    pub fn named(map: &str, name: &str) -> Self {
        Self::of(
            json!(["named-v1", map, K::PREFIX, name])
                .to_string()
                .as_bytes(),
        )
    }

    /// An ID that stands for exactly this content.
    pub fn of(content: &[u8]) -> Self {
        const {
            assert!(
                !K::RECORDING,
                "A recording's ID contains the time. Use now()"
            )
        }
        let hash = blake2s_simd::Params::new().hash_length(16).hash(content);
        let mut bytes = [0_u8; 16];
        bytes.copy_from_slice(hash.as_bytes());
        // Sets the version 4 layout, as Python's UUID(bytes=digest, version=4)
        // does. It draws nothing at random.
        Self::wrap(uuid::Builder::from_random_bytes(bytes).into_uuid())
    }

    /// A new ID for a recording that starts now.
    pub fn now() -> Self {
        const { assert!(K::RECORDING, "Only a recording's ID contains the time") }
        Self::wrap(Uuid::now_v7())
    }

    /// Accept a UUID that has the layout this kind uses.
    pub fn from_uuid(uuid: Uuid) -> Result<Self, String> {
        let version = if K::RECORDING {
            Version::SortRand
        } else {
            Version::Random
        };
        if uuid.get_version() == Some(version) && uuid.get_variant() == Variant::RFC4122 {
            Ok(Self::wrap(uuid))
        } else {
            Err(format!("Invalid {} ID", K::PREFIX))
        }
    }

    pub fn uuid(self) -> Uuid {
        self.uuid
    }

    fn wrap(uuid: Uuid) -> Self {
        Self {
            uuid,
            kind: PhantomData,
        }
    }
}

// Copying and comparing an ID means its UUID. Deriving these would also demand
// them of `K`, which has no values.
impl<K> Clone for Id<K> {
    fn clone(&self) -> Self {
        *self
    }
}

impl<K> Copy for Id<K> {}

impl<K> PartialEq for Id<K> {
    fn eq(&self, other: &Self) -> bool {
        self.uuid == other.uuid
    }
}

impl<K> Eq for Id<K> {}

impl<K> PartialOrd for Id<K> {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl<K> Ord for Id<K> {
    fn cmp(&self, other: &Self) -> Ordering {
        self.uuid.cmp(&other.uuid)
    }
}

impl<K> Hash for Id<K> {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.uuid.hash(state);
    }
}

#[cfg(test)]
mod tests;
