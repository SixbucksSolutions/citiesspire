//! IDs as people and files see them: the prefix, an underscore and a
//! lowercase UUID.
use crate::{Id, Kind};
use serde_core::{
    Deserialize, Deserializer, Serialize, Serializer,
    de::{Error, Visitor},
};
use std::{fmt, marker::PhantomData, str::FromStr};
use uuid::Uuid;

impl<K: Kind> fmt::Display for Id<K> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}_{}", K::PREFIX, self.uuid)
    }
}

/// The same text, so that no log shows a bare UUID.
impl<K: Kind> fmt::Debug for Id<K> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Display::fmt(self, f)
    }
}

impl<K: Kind> FromStr for Id<K> {
    type Err = String;

    /// Only the exact text that an ID displays is accepted, so equal IDs
    /// always have equal text.
    fn from_str(text: &str) -> Result<Self, String> {
        text.strip_prefix(K::PREFIX)
            .and_then(|rest| Uuid::try_parse(rest.strip_prefix('_')?).ok())
            .and_then(|uuid| Self::from_uuid(uuid).ok())
            .filter(|id| id.to_string() == text)
            .ok_or_else(|| format!("Invalid {} ID", K::PREFIX))
    }
}

impl<K: Kind> Serialize for Id<K> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.collect_str(self)
    }
}

impl<'de, K: Kind> Deserialize<'de> for Id<K> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct Text<K>(PhantomData<K>);
        impl<K: Kind> Visitor<'_> for Text<K> {
            type Value = Id<K>;

            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                write!(f, "text starting {}_", K::PREFIX)
            }

            fn visit_str<E: Error>(self, text: &str) -> Result<Id<K>, E> {
                text.parse().map_err(E::custom)
            }
        }
        deserializer.deserialize_str(Text(PhantomData))
    }
}
