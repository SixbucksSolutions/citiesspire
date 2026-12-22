//! Compact canonical movement records. Keep the complete live positions for
//! direct equality in memory. Persist counts, creation IDs and minute inspections.
use super::{
    Counts, START, STEPS,
    motion::{self, Pose},
    schedule::Batch,
};
use crate::{trace_queue::TraceQueue, workday::DemandEvent};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{self, BufWriter, Write},
    path::Path,
    time::Instant,
};

struct FileSink(BufWriter<File>);
impl Write for FileSink {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        self.0.write(b)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.0.flush()?;
        self.0.get_ref().sync_data()
    }
}

pub(crate) struct Log {
    queue: TraceQueue,
    hash: Sha256,
    matched: usize,
    poses: u64,
    size: usize,
    peak: usize,
    peak_exit: usize,
    encode_ns: u128,
    enqueue_ns: u128,
}
impl Log {
    pub fn new(path: &Path) -> Result<Self, String> {
        Self::with_limit(path, 4096)
    }

    pub(crate) fn with_limit(path: &Path, max_lines: usize) -> Result<Self, String> {
        let file = File::create_new(path).map_err(|e| e.to_string())?;
        let queue = TraceQueue::new(
            FileSink(BufWriter::with_capacity(256 * 1024, file)),
            max_lines,
            16 * 1024 * 1024,
        )
        .map_err(|e| e.to_string())?;
        Ok(Self {
            queue,
            hash: Sha256::new(),
            matched: 0,
            poses: 0,
            size: 0,
            peak: 0,
            peak_exit: 0,
            encode_ns: 0,
            enqueue_ns: 0,
        })
    }
    pub fn commit(
        &mut self,
        one: Vec<u8>,
        two: &[u8],
        pair: [Counts; 2],
        ns: u128,
    ) -> Result<(), String> {
        let accepted = self.append(
            one,
            two,
            pair[0].active + pair[1].active,
            pair[0].exit_queue,
            ns,
        )?;
        if !accepted {
            return Err("Traffic recording incomplete".into());
        }
        Ok(())
    }
    pub(crate) fn append(
        &mut self,
        one: Vec<u8>,
        two: &[u8],
        active: usize,
        west_exit: usize,
        ns: u128,
    ) -> Result<bool, String> {
        if one != two {
            return Err(format!(
                "Canonical JSON mismatch at movement {}",
                self.matched
            ));
        }
        self.encode_ns += ns;
        self.peak = self.peak.max(active);
        self.peak_exit = self.peak_exit.max(west_exit);
        self.poses += u64::try_from(active).map_err(|_| "Vehicle count out of range")?;
        self.matched += 1;
        self.size += one.len();
        self.hash.update(two);
        let now = Instant::now();
        let status = self.queue.enqueue(one);
        self.enqueue_ns += now.elapsed().as_nanos();
        Ok(!status.failed)
    }
    pub fn finish(self, path: &Path, expected: usize) -> Result<Value, String> {
        let start = Instant::now();
        let r = self.queue.finish();
        let finish_ns = start.elapsed().as_nanos();
        if r.error.is_some()
            || r.written != expected
            || r.written_bytes != self.size
            || self.matched != expected
        {
            return Err(format!(
                "Traffic trace incomplete: {:?}, {} written of {}, peak {} lines / {} bytes",
                r.error, r.written, expected, r.peak_lines, r.peak_bytes
            ));
        }
        let mut disk = File::open(path).map_err(|e| e.to_string())?;
        let mut actual = Sha256::new();
        use std::io::Read;
        let mut buffer = vec![0; 64 * 1024];
        loop {
            let n = disk.read(&mut buffer).map_err(|e| e.to_string())?;
            if n == 0 {
                break;
            }
            actual.update(&buffer[..n]);
        }
        let expected_hash = self.hash.finalize();
        if actual.finalize() != expected_hash {
            return Err("Saved traffic bytes changed".into());
        }
        use std::fmt::Write;
        let mut digest = String::new();
        for b in expected_hash {
            write!(digest, "{b:02x}").map_err(|e| e.to_string())?;
        }
        Ok(
            json!({"matched":self.matched,"pose_checks":self.poses,"bytes":r.written_bytes,"sha256":digest,
    "peak_active":self.peak,"peak_west_exit":self.peak_exit,"peak_lines":r.peak_lines,"peak_bytes":r.peak_bytes,
    "encode_ns":self.encode_ns,"enqueue_ns":self.enqueue_ns,"write_ns":r.write_ns,"finish_ns":finish_ns,"flush_ns":r.flush_ns}),
        )
    }
}

fn closeup(poses: &[Pose], west: &[DemandEvent]) -> Result<Vec<Value>, String> {
    let mut out = Vec::new();
    for p in poses {
        let distance = motion::END - p.front;
        if distance > 300_000 {
            continue;
        }
        let index = west
            .binary_search_by_key(&p.slot, |r| r.slot)
            .map_err(|_| "Missing west trip")?;
        let truck = west[index].truck;
        if distance <= -motion::length(truck) {
            return Err("Retired vehicle retained".into());
        }
        out.push(json!([p.slot, p.lane, distance, p.speed, truck]));
    }
    Ok(out)
}

pub(super) fn minute(
    second: u32,
    batch: &[Batch; 2],
    fifo: [Counts; 2],
    west: &[DemandEvent],
) -> Result<Value, String> {
    let micro = [batch[0].counts[STEPS - 1], batch[1].counts[STEPS - 1]];
    Ok(
        json!({"second":second+1,"micro":micro.map(Counts::object),"fifo":fifo.map(Counts::object),
  "exit":closeup(batch[0].at(STEPS-1),west)?}),
    )
}

pub(super) fn line(
    step: usize,
    sub: usize,
    pair: [Counts; 2],
    births: &[u8],
    view: &[u8],
    setup: &[u8],
) -> Result<Vec<u8>, String> {
    let mut buf = Vec::with_capacity(250 + births.len() + view.len() + setup.len());
    buf.extend_from_slice(br#"{"case":{},"event":"peak_frame","road_ids":{},"scenario":"morning_peak","schema":"citiesspire.turn.v2","seed":42,"#);
    if !setup.is_empty() {
        buf.extend_from_slice(b"\"setup\":");
        buf.extend_from_slice(setup);
        buf.push(b',');
    }
    buf.extend_from_slice(br#""state":{"sample":{"births":"#);
    buf.extend_from_slice(births);
    buf.extend_from_slice(br#","counts":"#);
    serde_json::to_writer(&mut buf, &pair.map(Counts::array)).map_err(|e| e.to_string())?;
    if !view.is_empty() {
        buf.extend_from_slice(b",\"minute\":");
        buf.extend_from_slice(view);
    }
    writeln!(
        buf,
        ",\"second\":{}}}}},\"substep\":{},\"tick\":{}}}",
        usize::try_from(START).map_err(|_| "Bad time")? + step / STEPS,
        sub,
        step
    )
    .map_err(|e| e.to_string())?;
    Ok(buf)
}
