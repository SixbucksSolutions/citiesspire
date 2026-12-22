//! Identities that a trip can name. Each is 16 bytes in memory and reads as
//! its kind, an underscore and a lowercase UUID.
//!
//! Memory (#0145): the same ID as text takes 44 bytes plus its bookkeeping.
//! The short form saves about 130 MiB on the Bay Bridge day, which is 231,000
//! trips in each of two runs. It also stops a vehicle from being passed where
//! a traveler belongs.
use serde_core::{
    Deserialize, Deserializer, Serialize, Serializer,
    de::{Error, Visitor},
};
use std::{fmt, str::FromStr};
use uuid::{Uuid, Variant, Version};

macro_rules! identity {
    ($(#[$doc:meta])* $name:ident, $kind:literal) => {
        $(#[$doc])*
        #[derive(Clone, Copy, Eq, Hash, Ord, PartialEq, PartialOrd)]
        pub struct $name(Uuid);

        impl $name {
            /// Accept a UUID with the version 4 layout.
            pub fn from_uuid(id: Uuid) -> Result<Self, String> {
                if id.get_version() == Some(Version::Random)
                    && id.get_variant() == Variant::RFC4122
                {
                    Ok(Self(id))
                } else {
                    Err(concat!("Invalid ", $kind, " ID").into())
                }
            }
        }

        impl FromStr for $name {
            type Err = String;

            /// Only the canonical text is accepted, so equal IDs have equal text.
            fn from_str(text: &str) -> Result<Self, String> {
                text.strip_prefix(concat!($kind, "_"))
                    .and_then(|suffix| Uuid::try_parse(suffix).ok())
                    .and_then(|id| Self::from_uuid(id).ok())
                    .filter(|id| id.to_string() == text)
                    .ok_or_else(|| concat!("Invalid ", $kind, " ID").into())
            }
        }

        impl fmt::Display for $name {
            fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                write!(f, concat!($kind, "_{}"), self.0)
            }
        }

        impl fmt::Debug for $name {
            fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                fmt::Display::fmt(self, f)
            }
        }

        impl Serialize for $name {
            fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
                serializer.collect_str(self)
            }
        }

        impl<'de> Deserialize<'de> for $name {
            fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
                struct Text;
                impl Visitor<'_> for Text {
                    type Value = $name;

                    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                        f.write_str(concat!("text starting ", $kind, "_"))
                    }

                    fn visit_str<E: Error>(self, text: &str) -> Result<$name, E> {
                        text.parse().map_err(E::custom)
                    }
                }
                deserializer.deserialize_str(Text)
            }
        }
    };
}

identity!(
    /// A vehicle, such as `vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e`.
    VehicleId,
    "vehicle"
);
identity!(
    /// A person who travels, such as `citizen_a4655e1a-5215-4393-bbb8-d7d336f72478`.
    TravelerId,
    "citizen"
);
