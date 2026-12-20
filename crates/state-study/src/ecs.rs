//! ECS adapters keep logical identities in components and backend handles private.

use crate::store::{Building, Car, Driver, Freight, Key, Motion, Resident, Store};

type Moving = (&'static Key, &'static mut Motion, &'static Driver);
type ReadCar = (&'static Key, &'static Motion, &'static Driver);
type Loaded = (&'static Key, &'static Freight);

pub(crate) struct Hecs {
    world: hecs::World,
    slots: Vec<Option<hecs::Entity>>,
    moving: hecs::PreparedQuery<Moving>,
    read: hecs::PreparedQuery<ReadCar>,
    loaded: hecs::PreparedQuery<Loaded>,
    residents: hecs::PreparedQuery<&'static Resident>,
    buildings: hecs::PreparedQuery<&'static Building>,
}

#[expect(
    clippy::expect_used,
    reason = "Study operations require a live slot with its fixed car components; stale removal is checked separately"
)]
impl Store for Hecs {
    fn new(slots: usize) -> Self {
        Self {
            world: hecs::World::new(),
            slots: vec![None; slots],
            moving: hecs::PreparedQuery::new(),
            read: hecs::PreparedQuery::new(),
            loaded: hecs::PreparedQuery::new(),
            residents: hecs::PreparedQuery::new(),
            buildings: hecs::PreparedQuery::new(),
        }
    }

    fn insert(&mut self, car: Car) {
        assert!(self.slots[car.key.slot].is_none());
        self.slots[car.key.slot] = Some(self.world.spawn((car.key, car.motion, car.driver)));
    }

    fn remove(&mut self, key: Key) {
        let Some(entity) = self.slots.get(key.slot).copied().flatten() else {
            return;
        };
        if self
            .world
            .get::<&Key>(entity)
            .is_ok_and(|stored| *stored == key)
        {
            self.world.despawn(entity).expect("mapped entity is live");
            self.slots[key.slot] = None;
        }
    }

    fn get(&mut self, slot: usize) -> Car {
        let entity = self.slots[slot].expect("live car slot");
        let (key, motion, driver) = self
            .world
            .query_one_mut::<(&Key, &Motion, &Driver)>(entity)
            .expect("live car");
        Car {
            key: *key,
            motion: *motion,
            driver: *driver,
        }
    }

    fn write(&mut self, slot: usize, motion: Motion) {
        let entity = self.slots[slot].expect("live car slot");
        *self
            .world
            .query_one_mut::<&mut Motion>(entity)
            .expect("car motion") = motion;
    }

    fn visit(&mut self, mut f: impl FnMut(Car)) {
        for (key, motion, driver) in self.read.query_mut(&mut self.world) {
            f(Car {
                key: *key,
                motion: *motion,
                driver: *driver,
            });
        }
    }
    fn each(&mut self, mut f: impl FnMut(Key, &mut Motion, Driver)) {
        for (key, motion, driver) in self.moving.query_mut(&mut self.world) {
            f(*key, motion, *driver);
        }
    }

    fn freight(&mut self, slot: usize, value: Option<Freight>) {
        let entity = self.slots[slot].expect("live car slot");
        if let Some(value) = value {
            self.world
                .insert_one(entity, value)
                .expect("mapped entity is live");
        } else {
            // Absence is valid when removing an already absent optional component.
            let _ = self.world.remove_one::<Freight>(entity);
        }
    }

    fn each_freight(&mut self, mut f: impl FnMut(Key, Freight)) {
        for (key, freight) in self.loaded.query_mut(&mut self.world) {
            f(*key, *freight);
        }
    }

    fn add_resident(&mut self, row: Resident) {
        self.world.spawn((row,));
    }
    fn add_building(&mut self, row: Building) {
        self.world.spawn((row,));
    }

    fn visit_cold(&mut self, mut person: impl FnMut(Resident), mut building: impl FnMut(Building)) {
        for row in self.residents.query_mut(&mut self.world) {
            person(*row);
        }
        for row in self.buildings.query_mut(&mut self.world) {
            building(*row);
        }
    }
}

pub(crate) struct Bevy {
    world: bevy_ecs::world::World,
    slots: Vec<Option<bevy_ecs::entity::Entity>>,
    moving: bevy_ecs::query::QueryState<Moving>,
    read: bevy_ecs::query::QueryState<(&'static Key, &'static Motion, &'static Driver)>,
    loaded: bevy_ecs::query::QueryState<Loaded>,
    residents: bevy_ecs::query::QueryState<&'static Resident>,
    buildings: bevy_ecs::query::QueryState<&'static Building>,
}

#[expect(
    clippy::expect_used,
    reason = "Study operations require a live slot with its fixed car components; stale removal is checked separately"
)]
impl Store for Bevy {
    fn new(slots: usize) -> Self {
        let mut world = bevy_ecs::world::World::new();
        Self {
            moving: world.query(),
            read: world.query(),
            loaded: world.query(),
            residents: world.query(),
            buildings: world.query(),
            world,
            slots: vec![None; slots],
        }
    }

    fn insert(&mut self, car: Car) {
        assert!(self.slots[car.key.slot].is_none());
        self.slots[car.key.slot] = Some(self.world.spawn((car.key, car.motion, car.driver)).id());
    }

    fn remove(&mut self, key: Key) {
        let Some(entity) = self.slots.get(key.slot).copied().flatten() else {
            return;
        };
        if self
            .world
            .get::<Key>(entity)
            .is_some_and(|stored| *stored == key)
        {
            assert!(self.world.despawn(entity));
            self.slots[key.slot] = None;
        }
    }

    fn get(&mut self, slot: usize) -> Car {
        let entity = self.slots[slot].expect("live car slot");
        let (key, motion, driver) = self.read.get(&self.world, entity).expect("live car");
        Car {
            key: *key,
            motion: *motion,
            driver: *driver,
        }
    }

    fn write(&mut self, slot: usize, motion: Motion) {
        let entity = self.slots[slot].expect("live car slot");
        *self.world.get_mut::<Motion>(entity).expect("car motion") = motion;
    }

    fn visit(&mut self, mut f: impl FnMut(Car)) {
        for (key, motion, driver) in self.read.iter(&self.world) {
            f(Car {
                key: *key,
                motion: *motion,
                driver: *driver,
            });
        }
    }
    fn each(&mut self, mut f: impl FnMut(Key, &mut Motion, Driver)) {
        for (key, mut motion, driver) in self.moving.iter_mut(&mut self.world) {
            f(*key, &mut motion, *driver);
        }
    }

    fn freight(&mut self, slot: usize, value: Option<Freight>) {
        let entity = self.slots[slot].expect("live car slot");
        let mut row = self.world.entity_mut(entity);
        if let Some(value) = value {
            row.insert(value);
        } else {
            row.remove::<Freight>();
        }
    }

    fn each_freight(&mut self, mut f: impl FnMut(Key, Freight)) {
        for (key, freight) in self.loaded.iter(&self.world) {
            f(*key, *freight);
        }
    }

    fn add_resident(&mut self, row: Resident) {
        self.world.spawn(row);
    }
    fn add_building(&mut self, row: Building) {
        self.world.spawn(row);
    }

    fn visit_cold(&mut self, mut person: impl FnMut(Resident), mut building: impl FnMut(Building)) {
        for row in self.residents.iter(&self.world) {
            person(*row);
        }
        for row in self.buildings.iter(&self.world) {
            building(*row);
        }
    }
}
