//! Account for original directional slots throughout the entire day.
//! No retained movement history: one path cursor per trip and route totals.
use super::{
    Counts,
    crossing::{Event, Pose},
    network::Network,
};
use crate::workday::DemandEvent;
use serde_json::{Value, json};

pub(super) struct Ledger {
    // 0 waiting for admission, path position + 1 active, MAX arrived.
    leg: Vec<usize>,
    pub routes: Vec<usize>,
    pub requested: usize,
    pub trucks: usize,
    pub finished_trucks: usize,
    pub arrived: usize,
    pub admitted: usize,
    pub transferred: usize,
    pub last_exit: usize,
    pub cost: u64,
}

impl Ledger {
    pub fn new(net: &Network, n: usize) -> Self {
        Self {
            leg: vec![0; n],
            routes: vec![0; net.paths.len()],
            requested: 0,
            trucks: 0,
            finished_trucks: 0,
            arrived: 0,
            admitted: 0,
            transferred: 0,
            last_exit: 0,
            cost: 0,
        }
    }
    pub fn verify(
        &mut self,
        net: &Network,
        demand: &[DemandEvent],
        step: usize,
        c: Counts,
        events: &[Event],
        births: &mut Vec<Value>,
    ) -> Result<(), String> {
        let second = step / 12;
        if step.is_multiple_of(12) {
            while let Some(r) = demand.get(self.requested) {
                if r.second as usize > second {
                    break;
                }
                if r.second as usize != second || r.slot as usize != self.requested {
                    return Err("Out of order departure".into());
                }
                let route = net.route(r.slot);
                self.routes[route] += 1;
                self.requested += 1;
                self.trucks += usize::from(r.truck);
                let mut record = r.record();
                record["route"] = json!(route);
                births.push(record);
            }
        }
        for &event in events {
            let slot = match event {
                Event::Admit(n) | Event::Exit(n) | Event::Transfer(n, _) => n,
            };
            let i = slot as usize;
            if i >= self.requested {
                return Err(format!("Unknown slot {slot} at {step}"));
            }
            let leg = &mut self.leg[i];
            let path = &net.paths[net.route(slot)];
            match event {
                Event::Admit(_) if *leg == 0 => {
                    *leg = 1;
                    self.admitted += 1;
                }
                Event::Transfer(_, next) if *leg > 0 && path.get(*leg) == Some(&next) => {
                    *leg += 1;
                    self.transferred += 1;
                }
                Event::Exit(_) if *leg == path.len() => {
                    *leg = usize::MAX;
                    self.arrived += 1;
                    self.finished_trucks += usize::from(demand[i].truck);
                    self.last_exit = step + 1;
                    self.cost += u64::try_from(step + 1).map_err(|_| "Bad clock")?
                        - u64::from(demand[i].second) * 12;
                }
                _ => return Err(format!("Invalid route event {event:?} at step {step}")),
            }
        }
        if c.requested != self.requested
            || c.arrived != self.arrived
            || c.offmap + c.active + c.arrived + c.unserved != self.requested
            || c.active + c.arrived != self.admitted
            || c.unserved != 0
            || !(c.offmap..=c.offmap + c.active).contains(&c.waiting)
        {
            return Err(format!("Unbalanced trip accounts at {step}"));
        }
        Ok(())
    }
    pub fn final_check(&self, net: &Network) -> Result<(), String> {
        let expected = net
            .paths
            .iter()
            .zip(&self.routes)
            .map(|(path, n)| (path.len() - 1) * n)
            .sum::<usize>();
        if self.leg.iter().any(|leg| *leg != usize::MAX)
            || expected != self.transferred
            || self.arrived != self.leg.len()
            || self.finished_trucks != self.trucks
        {
            return Err("Route or vehicle missing at final clearance".into());
        }
        Ok(())
    }
}

pub(super) fn layout(net: &Network) -> Value {
    let links: Vec<_> = net
        .links
        .iter()
        .map(|l| json!({"key":l.key,"id":l.id.to_string(),"length_mm":l.length}))
        .collect();
    let lanes: Vec<_> = (0..net.paths.len()).map(|i| net.lane(i)).collect();
    json!({"links":links,"paths":net.paths,"lanes":lanes})
}

pub(super) fn frame(
    elapsed: usize,
    counts: [Counts; 2],
    trucks: usize,
    poses: [&[Pose]; 2],
    nets: &[Network; 2],
) -> Result<Value, String> {
    let mut link_counts = nets.each_ref().map(|net| vec![[0_u32; 2]; net.links.len()]);
    let mut flow = [[[[0_u32; 2]; 30]; 5]; 2];
    for side in 0..2 {
        let net = &nets[side];
        let mut stopped = 0;
        for p in poses[side] {
            let cell = &mut link_counts[side][p.lane];
            let waiting = u32::from(p.speed == 0);
            cell[0] += 1;
            cell[1] += waiting;
            stopped += usize::from(p.speed == 0);
        }
        if stopped + counts[side].offmap != counts[side].waiting
            || poses[side].len() != counts[side].active
        {
            return Err("Wrong vehicle or stop count at inspection".into());
        }
        // Travel coordinates increase toward the destination on either side.
        // Count a passing driver once, on the lane of their committed
        // pose. The nominal route lane can differ during an overtake.
        let mut deck = vec![None; net.links.len()];
        for (route, path) in net.paths.iter().enumerate() {
            for &link in path {
                let key = &net.links[link].key;
                if !key.contains(".deck.") {
                    continue;
                }
                let start = match key.rsplit('.').next() {
                    Some("1") => 0,
                    Some("2") => 3_040_000,
                    Some("3") => 4_160_000,
                    _ => return Err("Unknown deck section".into()),
                };
                deck[link] = Some((usize::from(net.lane(route) - 1), start));
            }
        }
        for p in poses[side] {
            if let Some((lane, start)) = deck[p.lane] {
                let zone =
                    usize::try_from((start + p.front) / 240_000).map_err(|_| "Negative station")?;
                let cell = flow[side][lane].get_mut(zone).ok_or("Beyond deck")?;
                cell[0] += 1;
                cell[1] += u32::from(p.speed == 0);
            }
        }
    }
    let total = counts[0].requested + counts[1].requested;
    Ok(
        json!({"elapsed":elapsed,"counts":counts.map(Counts::object),"cars":total-trucks,"trucks":trucks,
        "flow":flow,"link_counts":link_counts}),
    )
}
