//! Matched native CPU sweep. Each busy merge feeds the next merge's ramp.
//! All workers commit the same fixed-size turn before the next dispatch.
mod team;
use super::{Config, Frame, Policy, busy_records, motion::MotionState, policies::STEPS};
use crate::identity::{LaneId, RoadSegmentId, TravelerId, VehicleId};
use serde_json::{Value, json};
use std::time::{Duration, Instant};

pub const TICKS: usize = 90;
pub const MOVEMENTS: usize = TICKS * STEPS;
const SEED: i64 = 42;
const WORLD: &str = "connected-merges-v1";
const LOCAL: usize = 30;
const MAX_LINKS: usize = 96;

#[derive(Clone, PartialEq, Eq)]
struct Origin {
    citizen: TravelerId,
    created: usize,
}

struct Link {
    cfg: Config,
    motion: MotionState,
    origins: Vec<Origin>,
    // One private destination slot per upstream through trip. An absent
    // arrival means its rear has not yet cleared the preceding road.
    incoming: Vec<Option<usize>>,
    inbox: Option<usize>,
    permit: Option<usize>,
    sent: usize,
    frames: Vec<Frame>,
    crossed: Option<usize>,
    work: Duration,
}

fn through(slot: usize, lane: u8) -> bool {
    slot != 0 && slot < LOCAL && lane == 1
}

impl Link {
    fn new(index: usize, links: usize) -> Result<Self, String> {
        let mut cfg = busy_records::config(SEED)?;
        if cfg.requests.len() != LOCAL {
            return Err("Changed busy merge demand".into());
        }
        let prev = (index + links - 1) % links;
        let mut origins = Vec::new();
        let mut incoming = vec![None; LOCAL];
        let stagger = index % 8 * 9;
        for r in &mut cfg.requests {
            r.id = VehicleId::create(SEED, WORLD, &json!([index, r.slot]))?;
            r.arrival += stagger;
            origins.push(Origin {
                citizen: TravelerId::create(SEED, WORLD, &json!([index, r.slot]))?,
                created: r.arrival,
            });
        }
        for (slot, target) in incoming.iter_mut().enumerate() {
            let mut r = cfg.requests[slot].clone();
            if !through(slot, r.lane) {
                continue;
            }
            r.id = VehicleId::create(SEED, WORLD, &json!([prev, slot]))?;
            origins.push(Origin {
                citizen: TravelerId::create(SEED, WORLD, &json!([prev, slot]))?,
                created: r.arrival - stagger + (prev % 8) * 9,
            });
            r.slot = cfg.requests.len();
            *target = Some(r.slot);
            r.arrival = usize::MAX;
            r.lane = 3;
            cfg.requests.push(r);
        }
        cfg.policy = Policy::Ring { permit: None };
        Ok(Self {
            motion: MotionState::new(&cfg),
            cfg,
            origins,
            incoming,
            inbox: None,
            permit: None,
            sent: 0,
            frames: Vec::with_capacity(STEPS),
            crossed: None,
            work: Duration::ZERO,
        })
    }

    fn work(&mut self, tick: usize) -> Result<(), String> {
        let now = Instant::now();
        self.frames.clear();
        self.crossed = None;
        self.cfg.policy = Policy::Ring {
            permit: self.permit,
        };
        for step in tick * STEPS..(tick + 1) * STEPS {
            let frame = self.motion.advance(&self.cfg, step, 0)?;
            for event in &frame.events {
                if event["event"] != "complete" {
                    continue;
                }
                let slot = super::number(&event["slot"])?;
                if through(slot, self.cfg.requests[slot].lane) {
                    if self.permit != Some(slot) || self.crossed.is_some() {
                        return Err("Unreserved transfer".into());
                    }
                    self.crossed = Some(slot);
                    self.sent += 1;
                    self.permit = None;
                }
            }
            if let Some(inbox) = self.inbox
                && frame.vehicles.iter().any(|v| v.slot == inbox)
            {
                self.inbox = None;
            }
            self.frames.push(frame);
        }
        self.work = now.elapsed();
        Ok(())
    }

    fn last(&self) -> &Frame {
        &self.frames[STEPS - 1]
    }

    fn receive(
        &mut self,
        id: VehicleId,
        origin: &Origin,
        slot: usize,
        next: usize,
    ) -> Result<(), String> {
        let local = self.incoming[slot].ok_or("Missing through movement")?;
        let request = &mut self.cfg.requests[local];
        if self.inbox.is_some()
            || request.arrival != usize::MAX
            || request.id != id
            || self.origins[local] != *origin
        {
            return Err("Duplicate, full or misdirected transfer".into());
        }
        request.arrival = next;
        self.inbox = Some(local);
        Ok(())
    }

    fn select(&self) -> Option<usize> {
        self.last()
            .vehicles
            .iter()
            .filter(|v| through(v.slot, self.cfg.requests[v.slot].lane) && v.x >= 400.0)
            .max_by(|a, b| a.x.total_cmp(&b.x).then_with(|| b.slot.cmp(&a.slot)))
            .map(|v| v.slot)
    }
}

#[derive(Default)]
struct Counts {
    active: usize,
    requested: usize,
    offmap: usize,
    queued: usize,
    transferred: usize,
    exited: usize,
    updates: usize,
    denied: usize,
    crossed_workers: usize,
    shifted: usize,
    changing: usize,
    peak: usize,
}

impl Counts {
    fn ledger(&self) -> [usize; 8] {
        [
            self.requested,
            self.active,
            self.offmap,
            self.exited,
            self.queued,
            self.transferred,
            self.denied,
            self.updates,
        ]
    }
}

fn connect(
    links: &mut [Box<Link>],
    tick: usize,
    workers: usize,
    counts: &mut Counts,
) -> Result<(), String> {
    let next = (tick + 1) * STEPS;
    // A handoff is eligible on the next tick, even across worker boundaries.
    // No new admission can influence the completed movement phases.
    let mut transit = 0;
    for source in 0..links.len() {
        if let Some(slot) = links[source].crossed {
            let target = (source + 1) % links.len();
            let id = links[source].cfg.requests[slot].id;
            let origin = links[source].origins[slot].clone();
            links[target].receive(id, &origin, slot, next)?;
            counts.transferred += 1;
            counts.crossed_workers += usize::from(
                team::owner(source, tick, workers) != team::owner(target, tick + 1, workers),
            );
            transit += 1;
        }
    }
    counts.active = 0;
    counts.exited = 0;
    counts.offmap = transit;
    counts.queued = transit;
    counts.requested = 0;
    for i in 0..links.len() {
        let dest = &links[(i + 1) % links.len()];
        let ready = dest.inbox.is_none() && dest.last().offmap == 0;
        let link = &mut links[i];
        if link.permit.is_none()
            && let Some(slot) = link.select()
        {
            if ready {
                link.permit = Some(slot)
            } else {
                counts.denied += 1
            }
        }
        counts.requested += link.cfg.requests[..LOCAL]
            .iter()
            .filter(|r| r.arrival < next)
            .count();
        counts.exited += link
            .motion
            .completed
            .checked_sub(link.sent)
            .ok_or("Invalid exits")?;
        let last = link.last();
        counts.active += last.vehicles.len();
        counts.offmap += last.offmap;
        counts.queued += last.offmap + last.vehicles.iter().filter(|p| p.speed <= 0.0).count();
        if tick + 1 < TICKS && team::owner(i, tick, workers) != team::owner(i, tick + 1, workers) {
            counts.shifted += last.vehicles.len();
            counts.changing += last.vehicles.iter().filter(|p| p.target.is_some()).count();
        }
        for f in &link.frames {
            counts.updates +=
                f.vehicles.len() + f.events.iter().filter(|e| e["event"] == "complete").count();
        }
    }
    counts.peak = counts.peak.max(counts.active);
    if counts.requested != counts.active + counts.offmap + counts.exited {
        return Err(format!("Unbalanced traffic at tick {tick}"));
    }
    Ok(())
}

/// The compact movement rows contain the full binary64 coordinates, not
/// rounded display poses. Worker assignment and measurements are excluded.
fn record(links: &[Box<Link>], index: usize, c: &Counts) -> Result<Vec<u8>, String> {
    let mut bytes = Vec::with_capacity(64 * 1024);
    let tick = links[0].frames[index].step;
    let mut sections = Vec::with_capacity(links.len());
    for (id, l) in links.iter().enumerate() {
        let f = &l.frames[index];
        let arrivals: Vec<_> = l
            .cfg
            .requests
            .iter()
            .filter(|r| r.arrival == tick)
            .map(|r| {
              let origin=&l.origins[r.slot];
              json!({"slot":r.slot,"id":r.id,"type":"vehicle","kind":r.kind,"lane":r.lane,
              "created_tick":origin.created/STEPS,"created_substep":origin.created%STEPS,
              "driver":{"id":origin.citizen,"type":"citizen","created_tick":origin.created/STEPS,"created_substep":origin.created%STEPS}})
            })
            .collect();
        let poses: Vec<_> = f
            .vehicles
            .iter()
            .map(|p| {
                (
                    p.slot,
                    p.lane,
                    p.target,
                    format!("{:016x}", p.x.to_bits()),
                    format!("{:016x}", p.y.to_bits()),
                    format!("{:016x}", p.speed.to_bits()),
                )
            })
            .collect();
        let seam = (index + 1 == STEPS).then_some((l.crossed, l.inbox, l.permit));
        sections.push((
            id, arrivals, poses, &f.events, &f.braking, f.offmap, &f.test, seam,
        ));
    }
    let ledger = (index + 1 == STEPS).then(|| c.ledger());
    // Use the same stable v2 clock and field ordering as the traffic reader.
    use std::io::Write;
    write!(bytes,"{{\"case\":{{}},\"event\":\"scale_frame\",\"road_ids\":{{}},\"scenario\":\"{WORLD}\",\"schema\":\"citiesspire.turn.v2\",\"seed\":{SEED},").map_err(|e|e.to_string())?;
    if tick == 0 {
        let mut layout = Vec::new();
        for n in 0..links.len() {
            let lanes = (1..=3)
                .map(|lane| {
                    Ok(
                        json!({"lane":lane,"type":"lane","created_tick":0,"created_substep":0,
                "id":LaneId::create(SEED,WORLD,&json!([n,lane]))?}),
                    )
                })
                .collect::<Result<Vec<_>, String>>()?;
            layout.push(json!({"link":n,"next":(n+1)%links.len(),"id":RoadSegmentId::create(SEED,WORLD,&json!(n))?,
             "type":"road_segment","created_tick":0,"created_substep":0,"lanes":lanes}));
        }
        let setup = json!({"scenario":WORLD,"layout":layout,"steps_per_tick":STEPS,"duration":MOVEMENTS-1,"inputs":{"links":links.len(),"topology":"directed-ring","vehicles_per_link":LOCAL}});
        write!(bytes, "\"setup\":{setup},").map_err(|e| e.to_string())?;
    }
    bytes.extend_from_slice(br#""state":{"sample":{"ledger":"#);
    serde_json::to_writer(&mut bytes, &ledger).map_err(|e| e.to_string())?;
    bytes.extend_from_slice(br#","links":"#);
    serde_json::to_writer(&mut bytes, &sections).map_err(|e| e.to_string())?;
    writeln!(bytes, "}}}},\"substep\":{index},\"tick\":{tick}}}").map_err(|e| e.to_string())?;
    Ok(bytes)
}

/// Run exactly the same link updates in timing and replay trials. Optional
/// evidence encoding happens after the full tick through commit is timed.
pub fn run(
    links: usize,
    workers: usize,
    mut emit: Option<&mut dyn FnMut(Vec<u8>) -> Result<(), String>>,
) -> Result<Value, String> {
    if !(2..=MAX_LINKS).contains(&links) || !(1..=64).contains(&workers) {
        return Err("Expected 2..96 links and 1..64 workers".into());
    }
    let ring = (0..links)
        .map(|i| Link::new(i, links).map(Box::new))
        .collect::<Result<Vec<_>, _>>()?;
    let mut counts = Counts::default();
    let mut ticks = Vec::new();
    let mut ledger = Vec::new();
    let mut loads = vec![Duration::ZERO; workers];
    let mut dispatch = Duration::ZERO;
    let mut commit = Duration::ZERO;
    team::run(
        ring,
        workers,
        TICKS,
        |link, tick| link.work(tick),
        |ring, tick, elapsed| {
            let started = Instant::now();
            connect(ring, tick, workers, &mut counts)?;
            let serial = started.elapsed();
            dispatch += elapsed;
            commit += serial;
            ticks.push((elapsed + serial).as_nanos());
            for (i, l) in ring.iter().enumerate() {
                loads[team::owner(i, tick, workers)] += l.work;
            }
            ledger.push(counts.ledger());
            if let Some(ref mut send) = emit {
                for k in 0..STEPS {
                    send(record(ring, k, &counts)?)?
                }
            }
            Ok(())
        },
    )?;
    let c = counts;
    Ok(
        json!({"links":links,"workers":workers,"ticks":TICKS,"steps":MOVEMENTS,"seed":SEED,
    "model":WORLD,"traffic":{"requested":c.requested,"active":c.active,"offmap":c.offmap,
    "queued":c.queued,"completed":c.exited,"transfers":c.transferred,"denied":c.denied,
    "peak_active":c.peak,"updates":c.updates,"ledger":ledger},
    "worker_transfers":c.crossed_workers,"shifted":c.shifted,"changing":c.changing,
    "timing":{"tick_ns":ticks,"elapsed_ns":(dispatch+commit).as_nanos(),"dispatch_ns":dispatch.as_nanos(),
    "commit_ns":commit.as_nanos(),"worker_ns":loads.into_iter().map(|d|d.as_nanos()).collect::<Vec<_>>()}}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::{BTreeMap, BTreeSet};

    #[test]
    fn handoff_preserves_identity_and_committed_turns() -> Result<(), String> {
        let mut prior = None;
        for workers in [1, 2, 5] {
            let mut lines = Vec::new();
            let result = run(
                3,
                workers,
                Some(&mut |line| {
                    lines.push(line);
                    Ok(())
                }),
            )?;
            assert_eq!(lines.len(), MOVEMENTS);
            if let Some(ref baseline) = prior {
                assert!(*baseline == lines);
                assert!(result["worker_transfers"].as_u64().is_some_and(|n| n > 0));
                assert!(result["changing"].as_u64().is_some_and(|n| n > 0));
            } else {
                let mut origins = BTreeMap::new();
                let mut delivered = BTreeSet::new();
                for (step, line) in lines.iter().enumerate() {
                    let row: Value = serde_json::from_slice(line).map_err(|e| e.to_string())?;
                    assert_eq!(row["tick"], step);
                    assert_eq!(row["substep"], step % STEPS);
                    if (step + 1) % STEPS == 0 {
                        assert_eq!(
                            row["state"]["sample"]["ledger"],
                            result["traffic"]["ledger"][step / STEPS]
                        );
                    }
                    if step == 0 {
                        assert_eq!(row["setup"]["layout"][2]["next"], 0);
                        assert!(
                            row["setup"]["layout"][2]["lanes"][1]["id"]
                                .as_str()
                                .is_some_and(|id| id.starts_with("lane_"))
                        );
                    }
                    for section in row["state"]["sample"]["links"].as_array().ok_or("Links")? {
                        let node = super::super::number(&section[0])?;
                        for arrival in section[1].as_array().ok_or("Missing arrivals")? {
                            let id = arrival["id"].as_str().ok_or("Missing ID")?.to_owned();
                            let birth = super::super::number(&arrival["created_tick"])? * STEPS
                                + super::super::number(&arrival["created_substep"])?;
                            if super::super::number(&arrival["slot"])? < LOCAL {
                                assert_eq!(birth, step);
                                assert!(
                                    origins
                                        .insert(id, (node, birth, arrival["driver"].clone()))
                                        .is_none()
                                );
                            } else {
                                assert_eq!(
                                    origins.get(&id),
                                    Some(&((node + 2) % 3, birth, arrival["driver"].clone()))
                                );
                                assert!(birth < step && delivered.insert(id));
                                assert_eq!(arrival["lane"], 3);
                                assert_eq!(step % STEPS, 0);
                            }
                        }
                    }
                }
                assert_eq!(origins.len(), 90);
                assert_eq!(delivered.len(), 15);
                prior = Some(lines);
            }
            assert_eq!(result["traffic"]["transfers"], 15);
            assert_eq!(
                result["timing"]["tick_ns"].as_array().map(Vec::len),
                Some(TICKS)
            );
            assert!(result["traffic"]["denied"].as_u64().is_some_and(|n| n > 0));
        }
        Ok(())
    }

    #[test]
    fn downstream_queue_holds_the_upstream_permit() -> Result<(), String> {
        let mut links = vec![Box::new(Link::new(0, 2)?), Box::new(Link::new(1, 2)?)];
        let mut counts = Counts::default();
        let mut blocked = false;
        for tick in 0..TICKS {
            for item in &mut links {
                item.work(tick)?;
            }
            let candidate = links[0].permit.is_none()
                && links[0].select().is_some()
                && links[1].last().offmap > 0;
            connect(&mut links, tick, 2, &mut counts)?;
            if candidate {
                assert!(links[0].permit.is_none());
                blocked = true;
            }
        }
        assert!(blocked && links[0].sent > 0);
        assert_eq!(
            counts.requested,
            counts.active + counts.offmap + counts.exited
        );
        for (n, w) in [(0, 1), (1, 2), (97, 2), (2, 0), (2, 65)] {
            assert!(run(n, w, None).is_err());
        }
        Ok(())
    }
}
