//! Portable test-state boundary. The experiment uses a generation plus logical
//! slot as its creation key. Native handles are never persisted.
use crate::store::{Building, Car, Freight, Resident, Store};
use crate::traffic::{Counts, initial};

pub(crate) fn populate<S: Store>(active: usize, cold: usize, reverse: bool) -> S {
    let mut store = S::new(active);
    for i in 0..cold {
        let id = if reverse { cold - 1 - i } else { i };
        let n = u64::try_from(id).unwrap_or_default();
        if id.is_multiple_of(4) {
            store.add_building(Building([n, 0, 32, n % 11, 0, 25]));
        } else {
            store.add_resident(Resident([n, n / 4, 0, n % 5]));
        }
    }
    for i in 0..active {
        let slot = if reverse { active - 1 - i } else { i };
        store.insert(initial(slot, 0));
    }
    store
}

#[derive(serde::Serialize, serde::Deserialize)]
pub(crate) struct Image {
    pub step: usize,
    pub totals: Counts,
    pub cars: Vec<Car>,
    freight: Vec<(crate::store::Key, Freight)>,
    people: Vec<Resident>,
    buildings: Vec<Building>,
}

impl Image {
    pub fn capture<S: Store>(s: &mut S, step: usize, totals: Counts) -> Self {
        let mut cars = Vec::new();
        s.visit(|car| cars.push(car));
        cars.sort_unstable_by_key(|c| c.key.slot);
        let mut freight = Vec::new();
        s.each_freight(|key, load| freight.push((key, load)));
        freight.sort_unstable_by_key(|row| row.0.slot);
        let (mut people, mut buildings) = (Vec::new(), Vec::new());
        s.visit_cold(|p| people.push(p), |b| buildings.push(b));
        people.sort_unstable_by_key(|r| r.0[0]);
        buildings.sort_unstable_by_key(|r| r.0[0]);
        Self {
            step,
            totals,
            cars,
            freight,
            people,
            buildings,
        }
    }
    pub fn restore<S: Store>(self) -> Result<S, String> {
        if !self
            .cars
            .iter()
            .enumerate()
            .all(|(slot, c)| c.key.slot == slot)
        {
            return Err("invalid checkpoint slots".into());
        }
        let mut s = S::new(self.cars.len());
        for v in self.buildings.into_iter().rev() {
            s.add_building(v);
        }
        for v in self.cars.iter().rev() {
            s.insert(*v);
        }
        for v in self.people.into_iter().rev() {
            s.add_resident(v);
        }
        for (key, load) in self.freight.into_iter().rev() {
            if self.cars.get(key.slot).map(|c| c.key) != Some(key) {
                return Err("stale checkpoint key".into());
            }
            s.freight(key.slot, Some(load));
        }
        Ok(s)
    }
    pub fn bytes(&self) -> Result<Vec<u8>, String> {
        serde_json::to_vec(self).map_err(|e| e.to_string())
    }
    pub fn decode(bytes: &[u8]) -> Result<Self, String> {
        serde_json::from_slice(bytes).map_err(|e| e.to_string())
    }
}
