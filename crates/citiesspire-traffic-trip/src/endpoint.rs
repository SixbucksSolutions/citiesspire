use citiesspire_id::NodeId;
use std::fmt;

/// Where a trip starts or ends: a node, by its ID or by its unique name.
/// Software that generates trips can use IDs. A person writing trips by hand
/// can use names. The engine looks the name up, so both mean the same place.
///
/// Text that reads exactly as a node's ID is an ID, and anything else is a name.
#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum Endpoint {
    Id(NodeId),
    Name(String),
}

impl Endpoint {
    /// The node's ID, unless this is a name that nobody has looked up.
    pub fn node(&self) -> Option<NodeId> {
        match self {
            Self::Id(id) => Some(*id),
            Self::Name(_) => None,
        }
    }
}

impl From<NodeId> for Endpoint {
    fn from(id: NodeId) -> Self {
        Self::Id(id)
    }
}

impl From<String> for Endpoint {
    fn from(text: String) -> Self {
        text.parse().map_or(Self::Name(text), Self::Id)
    }
}

impl From<&str> for Endpoint {
    fn from(text: &str) -> Self {
        text.to_owned().into()
    }
}

impl fmt::Display for Endpoint {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Id(id) => id.fmt(f),
            Self::Name(name) => name.fmt(f),
        }
    }
}
