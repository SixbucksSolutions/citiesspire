//! Dedicated, ordered native workers sharing the authoritative mutable bodies.
use super::*;
use std::sync::{Mutex, mpsc};
use std::time::{Duration, Instant};

const SHIFT_STEP: usize = 239;
const UPSTREAM: f64 = 180.0;
const ORIGINAL: f64 = 420.0;
const STEPS: usize = super::super::policies::STEPS;

struct Shared {
    state: MotionState,
    events: Vec<Value>,
    braking: Vec<usize>,
    test: Option<Value>,
    exits: Vec<Body>,
}
struct Job {
    phase: usize,
    step: usize,
    indices: Vec<usize>,
}
struct Visit {
    thread: std::thread::ThreadId,
    slots: Vec<usize>,
}
struct Receipt {
    step: usize,
    boundary: f64,
    bodies: Vec<(Body, usize, usize, Option<usize>)>,
}

pub(in super::super) fn run_team(
    cfg: &Config,
    policy: &str,
) -> Result<(Vec<Frame>, Value), String> {
    let workers = match policy {
        "one" => 1,
        "fixed" | "shifted" => 2,
        _ => return Err("Unknown worker policy".into()),
    };
    if cfg.policy != Policy::Weave || cfg.receiver_release.is_some() {
        return Err("Native team requires the open busy-weave policy".into());
    }
    let shared = Mutex::new(Shared {
        state: MotionState::new(cfg),
        events: Vec::new(),
        braking: Vec::new(),
        test: None,
        exits: Vec::new(),
    });
    std::thread::scope(|scope| {
        let mut senders = Vec::new();
        let mut receivers = Vec::new();
        let mut handles = Vec::new();
        for _ in 0..workers {
            let (tx, rx) = mpsc::channel::<Job>();
            let (done, result) = mpsc::channel::<Result<Visit, String>>();
            let state = &shared;
            handles.push(scope.spawn(move || {
                while let Ok(job) = rx.recv() {
                    let result = (|| {
                        let mut guard = state.lock().map_err(|_| "Worker state poisoned")?;
                        let Shared {
                            state,
                            events,
                            braking,
                            test,
                            exits,
                        } = &mut *guard;
                        let slots = job.indices.iter().map(|&i| state.cars[i].slot).collect();
                        if job.phase == 0 {
                            if let Some(value) = reserve_order(
                                cfg,
                                &mut state.cars,
                                &mut state.yielded,
                                events,
                                job.step,
                                &job.indices,
                            ) {
                                *test = Some(value);
                            }
                        } else {
                            state.completed += move_order(
                                cfg,
                                &mut state.cars,
                                events,
                                braking,
                                job.step,
                                None,
                                OPEN,
                                &job.indices,
                                Some(exits),
                            )?
                            .len();
                        }
                        Ok(Visit {
                            thread: std::thread::current().id(),
                            slots,
                        })
                    })();
                    if done.send(result).is_err() {
                        break;
                    }
                }
            }));
            senders.push(tx);
            receivers.push(result);
        }
        let result = execute(cfg, policy, workers, &shared, &senders, &receivers);
        drop(senders);
        for handle in handles {
            handle.join().map_err(|_| "Native worker panicked")?;
        }
        result
    })
}

fn execute(
    cfg: &Config,
    policy: &str,
    workers: usize,
    shared: &Mutex<Shared>,
    senders: &[mpsc::Sender<Job>],
    receivers: &[mpsc::Receiver<Result<Visit, String>>],
) -> Result<(Vec<Frame>, Value), String> {
    let mut owners = vec![None; cfg.requests.len()];
    let mut departed = vec![false; cfg.requests.len()];
    let mut prior: Vec<Option<Body>> = vec![None; cfg.requests.len()];
    let mut threads = vec![None; workers];
    let mut frames = Vec::new();
    let mut receipts = Vec::new();
    let mut groups = Vec::new();
    let mut elapsed = Duration::ZERO;
    let mut group = Duration::ZERO;
    let mut boundary = ORIGINAL;
    for step in 0..cfg.max_steps {
        let start = Instant::now();
        let (order, slots) = {
            let mut g = shared.lock().map_err(|_| "Worker state poisoned")?;
            g.state.admit(cfg, step);
            for c in &g.state.cars {
                if departed[c.slot] {
                    return Err("Retired body reappeared".into());
                }
                if let Some(previous) = &prior[c.slot] {
                    if previous != c {
                        return Err("Body changed across ownership commit".into());
                    }
                } else if c.x != 0.0 {
                    return Err("Unexpected admission position".into());
                }
                if owners[c.slot].is_none() {
                    owners[c.slot] = Some(usize::from(workers == 2 && c.x >= boundary));
                }
            }
            if owners.iter().flatten().count() != g.state.cars.len() {
                return Err("Missing owned body".into());
            }
            let order = front_order(&g.state.cars);
            let slots: Vec<_> = order.iter().map(|&i| g.state.cars[i].slot).collect();
            (order, slots)
        };
        let mut visits = [vec![None; owners.len()], vec![None; owners.len()]];
        // Exactly one owner batch is in flight. Waiting for its receipt
        // preserves the reference's front-first writes across the cut.
        for (phase, phase_visits) in visits.iter_mut().enumerate() {
            let mut begin = 0;
            while begin < order.len() {
                let worker = owners[slots[begin]].ok_or("Missing dispatch owner")?;
                let mut end = begin + 1;
                while end < order.len() && owners[slots[end]] == Some(worker) {
                    end += 1;
                }
                senders[worker]
                    .send(Job {
                        phase,
                        step,
                        indices: order[begin..end].to_vec(),
                    })
                    .map_err(|_| "Worker exited before dispatch")?;
                let visit = receivers[worker]
                    .recv()
                    .map_err(|_| "Worker exited before receipt")??;
                if threads[worker].is_some_and(|id| id != visit.thread)
                    || threads
                        .iter()
                        .enumerate()
                        .any(|(i, id)| i != worker && *id == Some(visit.thread))
                {
                    return Err("Worker thread identity mismatch".into());
                }
                threads[worker] = Some(visit.thread);
                if visit.slots != slots[begin..end] {
                    return Err("Missing or reordered worker visits".into());
                }
                for slot in visit.slots {
                    if phase_visits[slot].replace(worker).is_some() {
                        return Err("Duplicate phase execution".into());
                    }
                }
                begin = end;
            }
            if *phase_visits != owners {
                return Err("Missing or misrouted phase execution".into());
            }
        }
        if policy == "shifted" && step >= SHIFT_STEP {
            boundary = UPSTREAM;
        }
        let finished = {
            let mut g = shared.lock().map_err(|_| "Worker state poisoned")?;
            let mut next = vec![None; owners.len()];
            let mut bodies = Vec::new();
            for &i in &order {
                let car = &g.state.cars[i];
                let live = car.lane != 0;
                let body = if live {
                    car
                } else {
                    g.exits
                        .iter()
                        .find(|c| c.slot == car.slot)
                        .ok_or("Missing exit body")?
                };
                let owner = if live {
                    Some(usize::from(workers == 2 && body.x >= boundary))
                } else {
                    departed[car.slot] = true;
                    None
                };
                next[car.slot] = owner;
                prior[car.slot] = if live { Some(body.clone()) } else { None };
                bodies.push((
                    body.clone(),
                    visits[0][car.slot].ok_or("Missing decider")?,
                    visits[1][car.slot].ok_or("Missing executor")?,
                    owner,
                ));
            }
            // Publish the entire owner table after both phases. The next
            // dispatcher reads the same bodies, including in-progress changes.
            owners = next;
            g.state.cars.retain(|c| c.lane != 0);
            let mut vehicles: Vec<_> = g.state.cars.iter().map(|c| c.pose(cfg)).collect();
            vehicles.sort_by_key(|p| p.slot);
            let frame = Frame {
                step,
                vehicles,
                test: g.test.take(),
                events: std::mem::take(&mut g.events),
                braking: std::mem::take(&mut g.braking),
                offmap: g.state.pending.len(),
            };
            frames.push(frame);
            receipts.push(Receipt {
                step,
                boundary,
                bodies,
            });
            g.exits.clear();
            g.state.completed == cfg.requests.len()
        };
        let duration = start.elapsed();
        elapsed += duration;
        group += duration;
        if (step + 1) % STEPS == 0 {
            groups.push(group);
            group = Duration::ZERO;
        }
        if finished {
            break;
        }
    }
    if departed.iter().any(|done| !done) {
        return Err("Native team did not drain".into());
    }
    if threads.iter().any(Option::is_none) {
        return Err("Worker never executed".into());
    }
    let (tick, worst) = groups
        .iter()
        .enumerate()
        .max_by_key(|(_, duration)| *duration)
        .ok_or("Expected a full traffic tick")?;
    let evidence: Vec<_> = receipts
        .into_iter()
        .map(|r| {
            let bodies: Vec<_> = r
                .bodies
                .into_iter()
                .map(|(c, decider, executor, owner)| {
                    let mut lanes = vec![c.lane];
                    lanes.extend(c.target);
                    json!({
                        "slot":c.slot, "id":cfg.requests[c.slot].id,
                        "decider":decider, "executor":executor, "owner":owner,
                        "x":c.x, "lanes":lanes, "speed":c.speed,
                        "change_start":c.target.map(|_|c.start)
                    })
                })
                .collect();
            json!({"step":r.step,"boundary":r.boundary,"receipts":bodies})
        })
        .collect();
    let metrics = json!({
        "worst_us":worst.as_micros(),"tick":tick,"count":groups.len(),"steps":STEPS,
        "tail_steps":frames.len()%STEPS, "tail_us":group.as_micros(),
        "elapsed_us":elapsed.as_micros()
    });
    Ok((
        frames,
        json!({"policy":policy,"workers":workers,"metrics":metrics,"frames":evidence}),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn schedules_preserve_frames_and_live_handoff_state() -> Result<(), String> {
        let doc: Value = serde_json::from_slice(include_bytes!(
            "../../../../../prototypes/milestones/fixtures/v1/merge.json"
        ))
        .map_err(|e| e.to_string())?;
        let mut cfg = Config::load(&doc)?;
        cfg.policy = Policy::Weave;
        let expected = run(&cfg)?;
        for policy in ["one", "fixed", "shifted"] {
            let (frames, sidecar) = run_team(&cfg, policy)?;
            assert_eq!(frames.len(), expected.len());
            for (a, b) in frames.iter().zip(&expected) {
                assert_eq!(a.events, b.events);
                assert_eq!(a.test, b.test);
                assert_eq!(a.offmap, b.offmap);
                assert_eq!(a.braking, b.braking);
                assert_eq!(a.vehicles.len(), b.vehicles.len());
                for (p, q) in a.vehicles.iter().zip(&b.vehicles) {
                    assert_eq!((p.slot, p.lane, p.target), (q.slot, q.lane, q.target));
                    assert_eq!(p.x.to_bits(), q.x.to_bits());
                    assert_eq!(p.y.to_bits(), q.y.to_bits());
                    assert_eq!(p.speed.to_bits(), q.speed.to_bits());
                }
            }
            let evidence = sidecar["frames"].as_array().ok_or("Missing evidence")?;
            assert_eq!(evidence.len(), frames.len());
            assert_eq!(sidecar["metrics"]["tail_steps"], frames.len() % 12);
            let mut prior_owner = vec![None; cfg.requests.len()];
            let mut exits = vec![0; cfg.requests.len()];
            for (step, frame) in evidence.iter().enumerate() {
                assert_eq!(
                    frame["boundary"],
                    if policy == "shifted" && step >= 239 {
                        180.0
                    } else {
                        420.0
                    }
                );
                for r in frame["receipts"].as_array().ok_or("Missing receipts")? {
                    let slot = usize::try_from(r["slot"].as_u64().ok_or("Missing slot")?)
                        .map_err(|e| e.to_string())?;
                    assert_eq!(r["decider"], r["executor"]);
                    if let Some(owner) = prior_owner[slot] {
                        assert_eq!(r["executor"], owner);
                    }
                    prior_owner[slot] = r["owner"].as_u64();
                    if r["owner"].is_null() {
                        exits[slot] += 1;
                        assert_ne!(r["lanes"][0], 0);
                    }
                }
            }
            assert!(exits.iter().all(|n| *n == 1));
        }
        Ok(())
    }
}
