//! Dedicated workers exchange owned items with one ordered coordinator.
use std::sync::mpsc::{Receiver, SyncSender, sync_channel};
use std::thread;
use std::time::{Duration, Instant};

pub(super) fn owner(index: usize, tick: usize, workers: usize) -> usize {
    (index + usize::from(tick >= 20)) % workers
}

type Batch<T> = (usize, Vec<(usize, T)>);

struct Worker<T> {
    dispatch: SyncSender<Batch<T>>,
    receipt: Receiver<Result<Batch<T>, String>>,
    pending: Vec<(usize, T)>,
}

pub(super) fn run<T: Send, F, C>(
    items: Vec<T>,
    workers: usize,
    ticks: usize,
    work: F,
    commit: C,
) -> Result<(), String>
where
    F: Fn(&mut T, usize) -> Result<(), String> + Sync,
    C: FnMut(&mut [T], usize, Duration) -> Result<(), String>,
{
    if !(1..=64).contains(&workers) {
        return Err("Expected 1 to 64 native workers".into());
    }
    thread::scope(|scope| {
        let mut team = Vec::with_capacity(workers);
        let mut handles = Vec::with_capacity(workers);
        for _ in 0..workers {
            let (dispatch, jobs) = sync_channel::<Batch<T>>(1);
            let (done, receipt) = sync_channel(1);
            let (ready, started) = sync_channel(0);
            let work = &work;
            let handle = thread::Builder::new()
                .spawn_scoped(scope, move || {
                    if ready.send(()).is_err() {
                        return;
                    }
                    while let Ok((tick, mut batch)) = jobs.recv() {
                        let result = batch.iter_mut().try_for_each(|(_, item)| work(item, tick));
                        if done.send(result.map(|()| (tick, batch))).is_err() {
                            break;
                        }
                    }
                })
                .map_err(|error| error.to_string())?;
            handles.push(handle);
            started
                .recv()
                .map_err(|_| "Native worker failed to start")?;
            team.push(Worker {
                dispatch,
                receipt,
                pending: Vec::new(),
            });
        }
        let mut result = execute(items, &mut team, ticks, commit);
        // Close both ends before joining, even if an earlier worker failed.
        drop(team);
        for handle in handles {
            if handle.join().is_err() {
                result = Err("Native worker panicked".into());
            }
        }
        result
    })
}

fn execute<T>(
    mut items: Vec<T>,
    team: &mut [Worker<T>],
    ticks: usize,
    mut commit: impl FnMut(&mut [T], usize, Duration) -> Result<(), String>,
) -> Result<(), String> {
    let workers = team.len();
    let mut slots: Vec<Option<T>> = (0..items.len()).map(|_| None).collect();
    for tick in 0..ticks {
        let start = Instant::now();
        for (index, item) in items.drain(..).enumerate() {
            team[owner(index, tick, workers)]
                .pending
                .push((index, item));
        }
        for worker in &mut *team {
            worker
                .dispatch
                .send((tick, std::mem::take(&mut worker.pending)))
                .map_err(|_| "Native worker exited before dispatch")?;
        }
        for (id, worker) in team.iter_mut().enumerate() {
            let (step, batch) = worker
                .receipt
                .recv()
                .map_err(|_| "Missing worker receipt")??;
            if step != tick {
                return Err("Stale worker receipt".into());
            }
            worker.pending = batch;
            for (index, item) in worker.pending.drain(..) {
                if index >= slots.len()
                    || owner(index, tick, workers) != id
                    || slots[index].replace(item).is_some()
                {
                    return Err("Invalid or duplicate worker item".into());
                }
            }
        }
        for slot in &mut slots {
            items.push(slot.take().ok_or("Missing worker item")?);
        }
        commit(&mut items, tick, start.elapsed())?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn persistent_threads_rotate_ownership_and_keep_commit_order() -> Result<(), String> {
        let coordinator = thread::current().id();
        let mut ids = [None; 3];
        let mut commits = 0;
        run(
            (0..7).map(|i| Box::new((i, 0, coordinator))).collect(),
            3,
            22,
            |item, tick| {
                assert_eq!(item.1, 2 * tick);
                item.1 += 1;
                item.2 = thread::current().id();
                Ok(())
            },
            |items, tick, _| {
                assert_eq!(thread::current().id(), coordinator);
                assert_eq!((tick, items.len()), (commits, 7));
                for (i, item) in items.iter_mut().enumerate() {
                    assert_eq!((item.0, item.1), (i, 2 * tick + 1));
                    assert_ne!(item.2, coordinator);
                    let id = (i + usize::from(tick >= 20)) % 3;
                    if let Some(previous) = ids[id] {
                        assert_eq!(previous, item.2);
                    } else {
                        assert!(!ids.contains(&Some(item.2)));
                        ids[id] = Some(item.2);
                    }
                    item.1 += 1;
                }
                commits += 1;
                Ok(())
            },
        )?;
        assert_eq!(commits, 22);
        Ok(())
    }

    #[test]
    fn idle_workers_and_early_exits() -> Result<(), String> {
        let mut commits = 0;
        let result = run(
            vec![0],
            4,
            3,
            |_, _| Ok(()),
            |_, _, _| {
                commits += 1;
                Err("commit".into())
            },
        );
        assert_eq!(result, Err("commit".into()));
        assert_eq!(commits, 1);
        for workers in [0, 65] {
            assert!(run(vec![0], workers, 1, |_, _| Ok(()), |_, _, _| Ok(())).is_err());
        }
        for panic in [false, true] {
            let result = run(
                vec![0, 1, 2],
                3,
                3,
                |item, tick| {
                    if *item == 1 && tick == 1 {
                        if panic {
                            std::panic::resume_unwind(Box::new("worker"));
                        }
                        return Err("work".into());
                    }
                    Ok(())
                },
                |_, tick, _| {
                    assert_eq!(tick, 0);
                    Ok(())
                },
            );
            let message = if panic {
                "Native worker panicked"
            } else {
                "work"
            };
            assert_eq!(result, Err(message.into()));
        }
        Ok(())
    }
}
