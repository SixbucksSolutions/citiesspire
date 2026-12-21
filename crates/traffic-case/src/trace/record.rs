//! The authoritative callback receives an already committed turn. Timings and
//! queue state are observations and are never read by the movement model.
use crate::{
    commute::{AFTER, LAST},
    write_turn,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, Write},
    thread,
    time::{Duration, Instant},
};
use traffic_case::{
    merge::corridor::recovery::timed_commute,
    trace_queue::{Report, Snapshot, TraceQueue},
};

pub(super) const MAX_LINES: usize = 4096;
pub(super) const MAX_BYTES: usize = 16 * 1024 * 1024;
pub(super) const FAIL_AT: usize = 419;
pub(super) const DELAY_MS: u64 = 8;
pub(super) const STRIDE: usize = 16;

// One call per owned record, including a controlled storage stall or error.
struct Storage {
    file: File,
    slow: bool,
    fail: bool,
    count: usize,
}

impl Write for Storage {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        if self.fail && self.count == FAIL_AT {
            return Err(io::Error::other("Injected trace failure"));
        }
        if self.slow && self.count.is_multiple_of(STRIDE) {
            thread::sleep(Duration::from_millis(DELAY_MS));
        }
        self.file.write_all(buf)?;
        self.count += 1;
        Ok(buf.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()?;
        self.file.sync_data()
    }
}

enum Sink {
    Inline(Storage, Report),
    Queued(TraceQueue),
}

impl Sink {
    fn open(file: File, mode: &str) -> Result<Self, String> {
        let storage = Storage {
            file,
            slow: matches!(mode, "sync_slow" | "slow"),
            fail: mode == "failed",
            count: 0,
        };
        if matches!(mode, "sync" | "sync_slow") {
            Ok(Self::Inline(storage, Report::default()))
        } else {
            TraceQueue::new(storage, MAX_LINES, MAX_BYTES)
                .map(Self::Queued)
                .map_err(|e| e.to_string())
        }
    }
    fn push(&mut self, line: Vec<u8>) -> (Snapshot, u128) {
        match self {
            Self::Queued(q) => {
                let clock = Instant::now();
                let snap = q.enqueue(line);
                (snap, clock.elapsed().as_nanos())
            }
            Self::Inline(file, r) => {
                if r.error.is_none() {
                    r.accepted += 1;
                    let clock = Instant::now();
                    let result = file.write_all(&line);
                    r.write_ns += clock.elapsed().as_nanos();
                    if result.is_ok() {
                        r.written += 1;
                        r.written_bytes += line.len();
                    } else {
                        r.error = Some("write".into());
                    }
                }
                (
                    Snapshot {
                        lines: 0,
                        bytes: 0,
                        written: r.written,
                        failed: r.error.is_some(),
                    },
                    0,
                )
            }
        }
    }
    fn finish(self) -> Report {
        match self {
            Self::Queued(q) => q.finish(),
            Self::Inline(mut file, mut report) => {
                let clock = Instant::now();
                let result = file.flush();
                report.flush_ns = clock.elapsed().as_nanos();
                if result.is_err() {
                    report.error = Some("flush".into());
                }
                report
            }
        }
    }
}

struct Step {
    native: u128,
    encoding: u128,
    enqueue: u128,
    snapshot: Snapshot,
    active: u64,
    completed: u64,
}

impl Step {
    fn row(&self) -> Value {
        let s = self.snapshot;
        json!([
            self.native,
            self.encoding,
            self.enqueue,
            s.lines,
            s.bytes,
            s.written,
            s.failed,
            self.active,
            self.completed
        ])
    }
}

/// The small study retains per-step diagnostics. Ordinary commute runs keep
/// only aggregate counters and the bounded output queue.
pub(crate) struct Recording {
    pub metrics: Value,
    pub checkpoint: Option<Value>,
}

pub(crate) fn capture(
    workers: usize,
    start: Option<&[u8]>,
    saving: bool,
    file: Option<File>,
    mode: &str,
    detailed: bool,
) -> Result<Recording, String> {
    let first = if start.is_some() { AFTER + 1 } else { 0 };
    let last = if saving { AFTER } else { LAST };
    let clock = Instant::now();
    let mut sink = file.map(|f| Sink::open(f, mode)).transpose()?;
    let mut samples = Vec::<Step>::new();
    let mut digest = Sha256::new();
    let (mut steps, mut generated) = (0usize, 0usize);
    let (mut native, mut encoding, mut enqueue, mut audit) = (0, 0, 0, 0);
    let mut completed = 0;
    let mut producer_ticks = Vec::new();
    let producer = Instant::now();
    let mut lap = producer;
    let mut mark = |steps: usize| {
        if detailed && (steps.is_multiple_of(12) || first + steps == last + 1) {
            let now = Instant::now();
            producer_ticks.push(now.duration_since(lap).as_nanos());
            lap = now;
        }
    };
    let result = timed_commute(workers, start, saving.then_some(AFTER), |turn, elapsed| {
        let tick = first + steps;
        if turn["tick"] != tick || tick > last {
            return Err("Unexpected commute step".into());
        }
        native += elapsed.as_nanos();
        steps += 1;
        let counts = &turn["state"]["sample"]["counts"];
        completed = counts["completed"].as_u64().ok_or("Missing completions")?;
        let active = counts["active"].as_u64().ok_or("Missing active count")?;
        let Some(output) = sink.as_mut() else {
            samples.push(Step {
                native: elapsed.as_nanos(),
                encoding: 0,
                enqueue: 0,
                snapshot: Snapshot {
                    lines: 0,
                    bytes: 0,
                    written: 0,
                    failed: false,
                },
                active,
                completed,
            });
            mark(steps);
            return Ok(());
        };
        let begun = Instant::now();
        let mut line = Vec::new();
        write_turn(&mut line, &turn)?;
        let encoded = begun.elapsed().as_nanos();
        encoding += encoded;
        generated += line.len();
        if detailed {
            // This check also covers every generated line after a writer error.
            let measured = Instant::now();
            digest.update(&line);
            audit += measured.elapsed().as_nanos();
        }
        let (snapshot, queued) = output.push(line);
        enqueue += queued;
        if detailed {
            samples.push(Step {
                native: elapsed.as_nanos(),
                encoding: encoded,
                enqueue: queued,
                snapshot,
                active,
                completed,
            });
            mark(steps);
        }
        Ok(())
    });
    // Join even when the simulation returned an error. No disk wait can extend
    // the last commit timer or the producer interval.
    let loop_ns = producer.elapsed().as_nanos();
    let finish = Instant::now();
    let r = sink.map_or_else(Report::default, Sink::finish);
    let finish_ns = if mode == "off" {
        0
    } else {
        finish.elapsed().as_nanos()
    };
    let total_ns = clock.elapsed().as_nanos();
    let checkpoint = result?;
    if steps != last - first + 1 {
        return Err("Incomplete commute".into());
    }
    let complete = r.error.is_none()
        && r.accepted == steps
        && r.written == steps
        && r.written_bytes == generated;
    let mut metrics = json!({
       "mode":mode,"workers":workers,"steps":steps,"first":first,"last":last,"completed":completed,
       "complete":complete,"error":r.error,"generated_bytes":generated,
       "accepted":r.accepted,"written":r.written,"written_bytes":r.written_bytes,
       "peak_lines":r.peak_lines,"peak_bytes":r.peak_bytes,
       "native_ns":native,"encode_ns":encoding,"enqueue_ns":enqueue,"audit_ns":audit,
       "write_ns":r.write_ns,"flush_ns":r.flush_ns,"drain_ns":finish_ns.checked_sub(r.flush_ns).ok_or("Invalid flush interval")?,
       "loop_ns":loop_ns,"total_ns":total_ns
    });
    if detailed {
        if mode != "off" {
            metrics["generated_sha256"] = json!(crate::commute::hex(&digest.finalize())?);
        }
        metrics["samples"] = Value::Array(samples.iter().map(Step::row).collect());
        metrics["producer_tick_ns"] = json!(producer_ticks);
        metrics["tick_ns"] = json!(
            samples
                .chunks(12)
                .map(|group| group.iter().map(|s| s.native).sum::<u128>())
                .collect::<Vec<_>>()
        );
    }
    Ok(Recording {
        metrics,
        checkpoint,
    })
}
