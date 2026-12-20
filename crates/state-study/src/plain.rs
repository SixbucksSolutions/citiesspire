//! Standard-library baselines with the same logical components as both ECS worlds.
//! Rows stay dense on retirement. Slot lookup is explicit even if insertion is shuffled.

use crate::store::{Building, Car, Driver, Freight, Key, Motion, Resident, Store};

#[derive(Default)]
pub(crate) struct Rows(Vec<Car>);

#[derive(Default)]
pub(crate) struct Columns {
    keys: Vec<Key>,
    positions: Vec<Motion>,
    drivers: Vec<Driver>,
}

trait Storage: Default {
    fn len(&self) -> usize;
    fn push(&mut self, car: Car);
    fn remove(&mut self, i: usize);
    fn read(&self, i: usize) -> Car;
    fn motion(&mut self, i: usize) -> &mut Motion;
    fn each(&mut self, f: impl FnMut(Key, &mut Motion, Driver));
}
impl Storage for Rows {
    fn len(&self) -> usize {
        self.0.len()
    }
    fn push(&mut self, car: Car) {
        self.0.push(car);
    }
    fn remove(&mut self, i: usize) {
        self.0.swap_remove(i);
    }
    fn read(&self, i: usize) -> Car {
        self.0[i]
    }
    fn motion(&mut self, i: usize) -> &mut Motion {
        &mut self.0[i].motion
    }
    fn each(&mut self, mut f: impl FnMut(Key, &mut Motion, Driver)) {
        for car in &mut self.0 {
            f(car.key, &mut car.motion, car.driver);
        }
    }
}
impl Storage for Columns {
    fn len(&self) -> usize {
        self.keys.len()
    }
    fn push(&mut self, car: Car) {
        self.keys.push(car.key);
        self.positions.push(car.motion);
        self.drivers.push(car.driver);
    }
    fn remove(&mut self, i: usize) {
        self.keys.swap_remove(i);
        self.positions.swap_remove(i);
        self.drivers.swap_remove(i);
    }
    fn read(&self, i: usize) -> Car {
        Car {
            key: self.keys[i],
            motion: self.positions[i],
            driver: self.drivers[i],
        }
    }
    fn motion(&mut self, i: usize) -> &mut Motion {
        &mut self.positions[i]
    }
    fn each(&mut self, mut f: impl FnMut(Key, &mut Motion, Driver)) {
        for ((key, motion), driver) in self.keys.iter().zip(&mut self.positions).zip(&self.drivers)
        {
            f(*key, motion, *driver);
        }
    }
}

pub(crate) struct Plain<R> {
    data: R,
    index: Vec<usize>,
    freight: Vec<Option<Freight>>,
    people: Vec<Resident>,
    buildings: Vec<Building>,
}
pub(crate) type VecStore = Plain<Rows>;
pub(crate) type ColumnStore = Plain<Columns>;

const FREE: usize = usize::MAX;

impl<R: Storage> Store for Plain<R> {
    fn new(slots: usize) -> Self {
        Self {
            data: R::default(),
            index: vec![FREE; slots],
            freight: vec![None; slots],
            people: Vec::new(),
            buildings: Vec::new(),
        }
    }
    fn insert(&mut self, car: Car) {
        assert_eq!(self.index[car.key.slot], FREE);
        self.index[car.key.slot] = self.data.len();
        self.data.push(car);
    }
    fn remove(&mut self, key: Key) {
        let Some(&i) = self.index.get(key.slot) else {
            return;
        };
        if i == FREE || self.data.read(i).key != key {
            return;
        }
        self.data.remove(i);
        if i < self.data.len() {
            self.index[self.data.read(i).key.slot] = i;
        }
        self.freight[key.slot] = None;
        self.index[key.slot] = FREE;
    }
    fn get(&mut self, slot: usize) -> Car {
        self.data.read(self.index[slot])
    }
    fn write(&mut self, slot: usize, motion: Motion) {
        *self.data.motion(self.index[slot]) = motion;
    }
    fn visit(&mut self, mut f: impl FnMut(Car)) {
        for i in 0..self.data.len() {
            f(self.data.read(i));
        }
    }
    fn each(&mut self, f: impl FnMut(Key, &mut Motion, Driver)) {
        self.data.each(f);
    }
    fn freight(&mut self, slot: usize, value: Option<Freight>) {
        assert_ne!(self.index[slot], FREE);
        self.freight[slot] = value;
    }
    fn each_freight(&mut self, mut f: impl FnMut(Key, Freight)) {
        for (slot, value) in self.freight.iter().enumerate() {
            if let Some(v) = value {
                f(self.data.read(self.index[slot]).key, *v);
            }
        }
    }
    fn add_resident(&mut self, row: Resident) {
        self.people.push(row);
    }
    fn add_building(&mut self, row: Building) {
        self.buildings.push(row);
    }
    fn visit_cold(&mut self, person: impl FnMut(Resident), building: impl FnMut(Building)) {
        self.people.iter().copied().for_each(person);
        self.buildings.iter().copied().for_each(building);
    }
}
