//! Common value types. Slot is local to the study. Identical logical keys survive handle reuse.
//! Backend entity handles and the dense lookup table are private to each adapter.

#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
pub(crate) struct Key {
    pub slot: usize,
    pub generation: u32,
}
#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
pub(crate) struct Motion {
    pub x: i64,
    pub speed: i32,
    pub lane: u8,
    pub target: u8,
    pub remaining: u8,
    pub brakes: u32,
}
#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
pub(crate) struct Driver {
    pub top: i32,
    pub length: i32,
    pub route: u32,
}
#[derive(serde::Serialize, serde::Deserialize, Default, Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Car {
    pub key: Key,
    pub motion: Motion,
    pub driver: Driver,
}
// Rarely touched groups with different component sets, stored once per run.
#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
pub(crate) struct Resident(pub [u64; 4]);
#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
pub(crate) struct Building(pub [u64; 6]);
#[derive(
    serde::Serialize,
    serde::Deserialize,
    Default,
    Clone,
    Copy,
    Debug,
    PartialEq,
    Eq,
    bevy_ecs::component::Component,
)]
#[cfg_attr(feature = "sparse-freight", component(storage = "SparseSet"))]
pub(crate) struct Freight(pub u64);

pub(crate) trait Store: Sized {
    fn new(slots: usize) -> Self;
    // All cars have a unique dense slot. "insert" on a free slot only.
    fn insert(&mut self, car: Car);
    fn remove(&mut self, key: Key);
    fn get(&mut self, slot: usize) -> Car;
    fn write(&mut self, slot: usize, motion: Motion);
    // A gather or checkpoint must never mark a component changed.
    fn visit(&mut self, f: impl FnMut(Car));
    // Move-independent updates; order must not matter. Each live car exactly once.
    fn each(&mut self, f: impl FnMut(Key, &mut Motion, Driver));
    // Add/remove actual optional component (called on alternating batches).
    fn freight(&mut self, slot: usize, value: Option<Freight>);
    fn each_freight(&mut self, f: impl FnMut(Key, Freight));
    fn add_resident(&mut self, row: Resident);
    fn add_building(&mut self, row: Building);
    fn visit_cold(&mut self, person: impl FnMut(Resident), building: impl FnMut(Building));
}
