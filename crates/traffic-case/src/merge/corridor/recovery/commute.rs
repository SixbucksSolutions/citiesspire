//! Advance the fixed held corridor without computing a recording up front.
use super::{Live, RELEASE, Stream, WEST_OPEN, decode, envelope, receiver, records, west};
use serde_json::{Value, json};
use std::sync::mpsc::{Receiver, SyncSender, sync_channel};
use std::thread;
use std::time::{Duration, Instant};

// #0091's setup advertises the last committed step. Check this against
// the actual drain below. The ledger, not this number, retires the trips.
const HELD_DURATION: usize = 1134;
type Sample = Result<Option<Value>, String>;

impl Stream {
    fn advance_east(
        &mut self,
        step: usize,
        doc: &Value,
        prior_receiver: &mut Vec<usize>,
    ) -> Sample {
        let Some(frame) = self.advance(step, 0)? else {
            return Ok(None);
        };
        let rows = frame
            .vehicles
            .iter()
            .map(|p| records::vehicle(doc, &self.cfg, p))
            .collect::<Result<Vec<_>, _>>()?;
        let open = step >= self.cfg.receiver_release.ok_or("Missing gate")?;
        let receiver = receiver::measure(&rows, prior_receiver, open)?;
        Ok(Some(json!({"vehicles":rows,"events":frame.events,
            "counts":{"offmap":frame.offmap},"receiver":receiver})))
    }

    fn advance_west(&mut self, step: usize) -> Sample {
        self.advance(step, WEST_OPEN)?
            .map(|f| west::project(&self.cfg, f))
            .transpose()
    }
}

enum West<'a> {
    Inline(&'a mut Stream),
    Worker(SyncSender<usize>, Receiver<Sample>),
}

fn parallel(
    mut advance: impl FnMut(usize) -> Sample + Send,
    drive: impl FnOnce(West<'_>) -> Result<(), String>,
) -> Result<(), String> {
    thread::scope(|scope| {
        let (dispatch, steps) = sync_channel(0);
        let (send, result) = sync_channel(0);
        let handle = thread::Builder::new()
            .spawn_scoped(scope, move || {
                while let Ok(step) = steps.recv() {
                    if send.send(advance(step)).is_err() {
                        break;
                    }
                }
            })
            .map_err(|e| format!("Cannot start west worker: {e}"))?;
        // drive owns both endpoints. Returning on an east or output error
        // releases a worker waiting on either send or receive before join.
        let outcome = drive(West::Worker(dispatch, result));
        handle.join().map_err(|_| "West worker panicked")?;
        outcome
    })
}

impl Live {
    pub(super) fn drive(
        &mut self,
        workers: usize,
        stop_after: Option<usize>,
        mut emit: impl FnMut(Value, Duration) -> Result<(), String>,
    ) -> Result<(), String> {
        let mut steps = |mut west: West<'_>| {
            while self.crossing.ledger.arrived.len() != self.crossing.trips.len() {
                let step = self.next;
                if step >= self.east.cfg.max_steps {
                    return Err("Step outside live corridor".into());
                }
                let started = Instant::now();
                if let West::Worker(dispatch, _) = &west {
                    dispatch.send(step).map_err(|_| "West worker stopped")?;
                }
                let east = self
                    .east
                    .advance_east(step, &self.doc, &mut self.prior_receiver)?;
                let westbound = match &mut west {
                    West::Inline(stream) => stream.advance_west(step)?,
                    West::Worker(_, result) => result.recv().map_err(|_| "Missing west step")??,
                };
                let mut turn = self
                    .crossing
                    .commit(step, east.as_ref(), westbound.as_ref())?;
                if step == 0 {
                    turn["setup"] = self.crossing.setup(HELD_DURATION, RELEASE);
                }
                self.next += 1;
                // Close the simulation interval before any recording callback.
                // Neither this observation nor the output schedule enters a turn.
                let elapsed = started.elapsed();
                emit(turn, elapsed)?;
                if stop_after == Some(step) {
                    break;
                }
            }
            Ok(())
        };
        match workers {
            1 => steps(West::Inline(&mut self.west)),
            2 => parallel(|step| self.west.advance_west(step), steps),
            _ => Err("Expected one or two corridor workers".into()),
        }
    }
}

/// Run the held 26-trip commute from its inputs or a canonical checkpoint
/// line. Emit only newly committed turns, including the requested stop.
/// Supply a future stop before the last exit to return a checkpoint, or
/// omit the stop to drain the entire remaining commute.
pub fn commute(
    workers: usize,
    start: Option<&[u8]>,
    stop_after: Option<usize>,
    mut emit: impl FnMut(Value) -> Result<(), String>,
) -> Result<Option<Value>, String> {
    timed_commute(workers, start, stop_after, |turn, _| emit(turn))
}

/// Same crossing with dispatch-through-commit time per movement step.
/// Recording, initialization and checkpoint generation are outside each interval.
pub fn timed_commute(
    workers: usize,
    start: Option<&[u8]>,
    stop_after: Option<usize>,
    emit: impl FnMut(Value, Duration) -> Result<(), String>,
) -> Result<Option<Value>, String> {
    let mut run = start.map_or_else(Live::new, decode)?;
    if stop_after.is_some_and(|step| !(run.next..HELD_DURATION).contains(&step)) {
        return Err("Invalid save boundary".into());
    }
    run.drive(workers, stop_after, emit)?;
    if let Some(step) = stop_after {
        if run.done() || run.next != step + 1 {
            return Err("Save before the last exit".into());
        }
        return envelope(run.image()?).map(Some);
    }
    if run.next != HELD_DURATION + 1 {
        return Err("Held corridor duration changed".into());
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn persistent_worker_joins_on_either_direction_failing() {
        let caller = thread::current().id();
        for failure in ["east", "west", "West worker panicked"] {
            let mut owner = None;
            let result = parallel(
                |step| {
                    let id = thread::current().id();
                    assert_ne!(id, caller);
                    assert_eq!(*owner.get_or_insert(id), id);
                    match (step, failure) {
                        (2, "west") => Err("west".into()),
                        (2, "West worker panicked") => std::panic::resume_unwind(Box::new("west")),
                        _ => Ok(Some(json!(step))),
                    }
                },
                |worker| {
                    let West::Worker(dispatch, receipt) = worker else {
                        return Err("Missing worker".into());
                    };
                    for step in 0..3 {
                        dispatch.send(step).map_err(|_| "Dispatch failed")?;
                        if step == 2 && failure == "east" {
                            return Err("east".into());
                        }
                        assert_eq!(receipt.recv().map_err(|_| "No result")??, Some(json!(step)));
                    }
                    Ok(())
                },
            );
            assert_eq!(result, Err(failure.into()));
            assert!(owner.is_some());
        }
    }
}
