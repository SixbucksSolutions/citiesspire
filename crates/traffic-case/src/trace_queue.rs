//! Single-producer trace recording. Admission bounds the entire outstanding
//! prefix (queued plus writing), independently of when the worker receives it.
//! Only the worker touches the sink, and never under the accounting lock.

use std::{
    io::{self, Write},
    sync::{Arc, Mutex, MutexGuard, mpsc},
    thread::{self, JoinHandle},
    time::Instant,
};

/// Outstanding work at admission. Failed recordings stay failed. A write
/// failure leaves the uncompleted suffix charged, even if the sink wrote part.
#[derive(Debug, Clone, Copy)]
pub struct Snapshot {
    pub lines: usize,
    pub bytes: usize,
    pub written: usize,
    pub failed: bool,
}

/// Only complete lines count as written. Successful recording also requires
/// a successful flush. Peak bytes measure owned Vec capacities, excluding
/// channel metadata, the caller's encoder, and buffering inside the sink.
#[derive(Default, Debug)]
#[must_use = "check error before treating the trace as complete"]
pub struct Report {
    pub accepted: usize,
    pub written: usize,
    pub written_bytes: usize,
    pub peak_lines: usize,
    pub peak_bytes: usize,
    pub write_ns: u128,
    pub flush_ns: u128,
    pub error: Option<String>,
}

#[derive(Default)]
struct State {
    outstanding_bytes: usize,
    accepted_bytes: usize,
    report: Report,
}

impl State {
    fn snapshot(&self) -> Snapshot {
        Snapshot {
            lines: self.report.accepted - self.report.written,
            bytes: self.outstanding_bytes,
            written: self.report.written,
            failed: self.report.error.is_some(),
        }
    }
}

fn lock(state: &Mutex<State>) -> MutexGuard<'_, State> {
    state.lock().unwrap_or_else(|e| e.into_inner())
}

enum Message {
    Line(Vec<u8>),
    Finish,
}

#[must_use = "finish the recording after stopping the simulation clock"]
pub struct TraceQueue {
    tx: mpsc::Sender<Message>,
    worker: JoinHandle<()>,
    state: Arc<Mutex<State>>,
    max_lines: usize,
    max_bytes: usize,
}

impl TraceQueue {
    pub fn new<W: Write + Send + 'static>(
        writer: W,
        max_lines: usize,
        max_bytes: usize,
    ) -> io::Result<Self> {
        if max_lines == 0 || max_bytes == 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "Trace limits must be positive",
            ));
        }
        // Admission below is the only path into this channel. A separate
        // channel bound would miss in-flight buffers and reserve slots for
        // the worst case even when the byte limit binds first.
        let (tx, rx) = mpsc::channel();
        let state = Arc::new(Mutex::new(State::default()));
        let progress = Arc::clone(&state);
        let worker = thread::Builder::new()
            .name("trace-writer".into())
            .spawn(move || record(writer, rx, &progress))?;
        Ok(Self {
            tx,
            worker,
            state,
            max_lines,
            max_bytes,
        })
    }

    /// Accept exactly one LF-terminated line without waiting for disk or
    /// available capacity. On overflow or malformed input, close admission
    /// permanently but let the worker drain the already accepted prefix.
    pub fn enqueue(&mut self, line: Vec<u8>) -> Snapshot {
        let capacity = line.capacity();
        let bytes = line.len();
        let valid = line
            .strip_suffix(b"\n")
            .is_some_and(|s| !s.contains(&b'\n'));
        let mut state = lock(&self.state);
        let before = state.snapshot();
        if before.failed {
            return before;
        }
        if self.worker.is_finished() {
            state.report.error = Some("worker_panic".into());
        } else if !valid {
            state.report.error = Some("invalid_line".into());
        } else if before.lines >= self.max_lines
            || capacity > self.max_bytes - before.bytes
            || state.accepted_bytes.checked_add(bytes).is_none()
        {
            state.report.error = Some("overflow".into());
        } else if self.tx.send(Message::Line(line)).is_err() {
            state.report.error = Some("worker_panic".into());
        } else {
            // Every admitted line has at least one byte, so this also
            // bounds the cumulative line and written-byte counters.
            state.accepted_bytes += bytes;
            state.report.accepted += 1;
            state.outstanding_bytes += capacity;
            state.report.peak_lines = state.report.peak_lines.max(before.lines + 1);
            state.report.peak_bytes = state.report.peak_bytes.max(state.outstanding_bytes);
        }
        state.snapshot()
    }

    /// Wait for all admitted work and one final flush. Sink failures take
    /// precedence over admission failures because even the prefix is unsafe.
    pub fn finish(self) -> Report {
        let sent = self.tx.send(Message::Finish);
        let joined = self.worker.join();
        let mut report = std::mem::take(&mut lock(&self.state).report);
        if joined.is_err() || (sent.is_err() && report.error.is_none()) {
            report.error = Some("worker_panic".into());
        }
        report
    }
}

fn record(mut writer: impl Write, rx: mpsc::Receiver<Message>, state: &Mutex<State>) {
    for message in rx {
        let Message::Line(line) = message else {
            let start = Instant::now();
            let result = writer.flush();
            let elapsed = start.elapsed();
            let mut state = lock(state);
            state.report.flush_ns = elapsed.as_nanos();
            if result.is_err() {
                state.report.error = Some("flush".into());
            }
            return;
        };
        let (bytes, charge) = (line.len(), line.capacity());
        let start = Instant::now();
        let result = writer.write_all(&line);
        let elapsed = start.elapsed();
        drop(line);
        let mut state = lock(state);
        state.report.write_ns += elapsed.as_nanos();
        if result.is_err() {
            state.report.error = Some("write".into());
            return;
        }
        state.report.written += 1;
        state.report.written_bytes += bytes;
        state.outstanding_bytes -= charge;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    type TestResult = Result<(), Box<dyn std::error::Error>>;
    const TIMEOUT: Duration = Duration::from_secs(5);

    /// The test controls exactly when the first write can finish. Bound the
    /// wait so a producer regression fails the test instead of hanging it.
    struct Gate {
        entered: mpsc::Sender<()>,
        release: mpsc::Receiver<()>,
        flushed: mpsc::Sender<Vec<u8>>,
        output: Vec<u8>,
        fault: &'static str,
    }

    impl Write for Gate {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            if self.output.is_empty() {
                self.entered.send(()).map_err(io::Error::other)?;
                self.release
                    .recv_timeout(TIMEOUT)
                    .map_err(io::Error::other)?;
            } else if self.fault == "panic" {
                panic!("injected worker failure");
            } else if self.fault == "write" {
                if self.output.ends_with(b"\n") {
                    self.output.push(buf[0]);
                    return Ok(1);
                }
                return Err(io::Error::other("injected short write"));
            }
            self.output.extend_from_slice(buf);
            Ok(buf.len())
        }

        fn flush(&mut self) -> io::Result<()> {
            self.flushed
                .send(self.output.clone())
                .map_err(io::Error::other)?;
            if self.fault == "flush" {
                return Err(io::Error::other("injected flush failure"));
            }
            Ok(())
        }
    }

    fn exercise(max_lines: usize, max_bytes: usize, fault: &'static str) -> TestResult {
        let (entered, writing) = mpsc::channel();
        let (unblock, release) = mpsc::channel();
        let (flushed, output) = mpsc::channel();
        let sink = Gate {
            entered,
            release,
            flushed,
            output: Vec::new(),
            fault,
        };
        let mut queue = TraceQueue::new(sink, max_lines, max_bytes)?;
        let mut first = Vec::with_capacity(32);
        first.extend_from_slice(b"a\n");
        let second = b"bb\n".to_vec();
        let charge = first.capacity() + second.capacity();
        assert!(!queue.enqueue(first).failed);
        writing.recv_timeout(TIMEOUT)?;
        let full = queue.enqueue(second);
        assert!(!full.failed);
        assert_eq!((full.lines, full.bytes, full.written), (2, charge, 0));
        if fault == "overflow" {
            let rejected = queue.enqueue(b"c\n".to_vec());
            assert!(rejected.failed);
            assert_eq!((rejected.lines, rejected.bytes), (2, charge));
        }
        assert!(output.try_recv().is_err());
        unblock.send(())?;
        let report = queue.finish();
        assert_eq!(
            (report.accepted, report.peak_lines, report.peak_bytes),
            (2, 2, charge)
        );
        if matches!(fault, "write" | "panic") {
            assert_eq!((report.written, report.written_bytes), (1, 2));
            assert!(output.try_recv().is_err());
        } else {
            assert_eq!((report.written, report.written_bytes), (2, 5));
            assert_eq!(output.try_recv()?, b"a\nbb\n");
            assert!(output.try_recv().is_err());
        }
        let expected = match fault {
            "panic" => Some("worker_panic"),
            "" => None,
            other => Some(other),
        };
        assert_eq!(report.error.as_deref(), expected);
        Ok(())
    }

    #[test]
    fn blocked_writer_keeps_fifo_order_and_in_flight_charge() -> TestResult {
        exercise(2, 35, "")?;
        exercise(2, 100, "overflow")?;
        exercise(3, 35, "overflow")
    }

    #[test]
    fn failures_with_full_backlog_report_only_completed_lines() -> TestResult {
        exercise(2, 35, "write")?;
        exercise(2, 35, "flush")?;
        exercise(2, 35, "panic")
    }

    #[test]
    fn idle_writer_releases_capacity_without_flushing() -> TestResult {
        let (entered, writing) = mpsc::channel();
        let (unblock, release) = mpsc::channel();
        let (flushed, output) = mpsc::channel();
        let sink = Gate {
            entered,
            release,
            flushed,
            output: Vec::new(),
            fault: "",
        };
        let mut queue = TraceQueue::new(sink, 1, 2)?;
        assert!(!queue.enqueue(b"a\n".to_vec()).failed);
        writing.recv_timeout(TIMEOUT)?;
        unblock.send(())?;
        let start = Instant::now();
        while lock(&queue.state).report.written == 0 {
            assert!(start.elapsed() < TIMEOUT);
            thread::yield_now();
        }
        assert!(output.try_recv().is_err());
        let next = queue.enqueue(b"b\n".to_vec());
        assert!(!next.failed);
        assert_eq!((next.written, next.lines, next.bytes), (1, 1, 2));
        let report = queue.finish();
        assert_eq!(report.error, None);
        assert_eq!((report.peak_lines, report.peak_bytes), (1, 2));
        assert_eq!(output.try_recv()?, b"a\nb\n");
        assert!(output.try_recv().is_err());
        Ok(())
    }

    #[test]
    fn refused_lines_permanently_stop_admission() -> TestResult {
        assert!(TraceQueue::new(io::sink(), 0, 10).is_err());
        assert!(TraceQueue::new(io::sink(), 1, 0).is_err());
        let mut oversized = Vec::with_capacity(64);
        oversized.extend_from_slice(b"a\n");
        for (line, reason) in [
            (oversized, "overflow"),
            (b"missing LF".to_vec(), "invalid_line"),
            (b"a\nb\n".to_vec(), "invalid_line"),
        ] {
            let mut queue = TraceQueue::new(io::sink(), 1, 16)?;
            assert!(queue.enqueue(line).failed);
            assert!(queue.enqueue(b"b\n".to_vec()).failed);
            let report = queue.finish();
            assert_eq!(report.error.as_deref(), Some(reason));
            assert_eq!(
                (report.accepted, report.written, report.peak_bytes),
                (0, 0, 0)
            );
        }
        Ok(())
    }
}
