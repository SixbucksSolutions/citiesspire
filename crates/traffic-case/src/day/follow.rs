//! Observe the selected directional slots, without feeding recorded state
//! back into motion. Keep matched decisions in memory until timing stops.
use super::{Batch, Event, Network, Request, STEPS, record};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs::File,
    io::{BufWriter, Read, Write},
    path::Path,
};

// Leg and link are zero-based. The front is local to that link.
pub(super) type Position = (u8, usize, i32, i32);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Limit {
    pub front: i32,
    pub reason: &'static str,
    pub leader: Option<u32>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Decision {
    pub slot: u32,
    pub event: &'static str,
    pub before: Option<Position>,
    pub after: Option<Position>,
    pub following: bool,
    pub limit: Option<Limit>,
}

impl Decision {
    pub fn wait(slot: u32) -> Self {
        Self {
            slot,
            event: "wait",
            before: None,
            after: None,
            following: false,
            limit: None,
        }
    }

    fn row(self, tick: usize) -> Value {
        let reason = self.limit.map_or_else(
            || match self.event {
                "wait" => "offmap",
                "exit" => "exit",
                _ => "reserved",
            },
            |limit| limit.reason,
        );
        json!({"tick":tick,"slot":self.slot,"event":self.event,
            "before":self.before,"after":self.after,"following":self.following,
            "limit_mm":self.limit.map(|l|l.front),"leader_slot":self.limit.and_then(|l|l.leader),
            "reason":reason})
    }
}

pub(super) struct Track {
    pub slot: u32,
    first: usize,
    birth: Value,
    decisions: Vec<Decision>,
}

impl Track {
    pub fn new(net: &Network, request: &Request) -> Self {
        let mut birth = request.record();
        birth["route"] = json!(net.route(request.slot));
        Self {
            slot: request.slot,
            first: request.second as usize * STEPS,
            birth,
            decisions: Vec::new(),
        }
    }

    pub fn compare(&mut self, dir: &Path, tick: usize, a: &Batch, b: &Batch) -> Result<(), String> {
        let sub = tick % STEPS;
        let (one, two) = (a.decisions[sub], b.decisions[sub]);
        if one != two {
            record::save(
                &dir.join("difference.json"),
                &json!({"step":tick,"direction":self.birth["direction"],
                    "one_decision":one.map(|d|d.row(tick)),"two_decision":two.map(|d|d.row(tick))}),
            )?;
            return Err(format!("Follow replay diverged at movement {tick}"));
        }
        let previous = self.decisions.last();
        if tick < self.first || previous.is_some_and(|d| d.event == "exit") {
            return one
                .is_none()
                .then_some(())
                .ok_or_else(|| format!("Decision outside trip at {tick}"));
        }
        let row = one.ok_or_else(|| format!("Missing decision at {tick}"))?;
        let event = a.events(sub).iter().find_map(|&e| match e {
            Event::Admit(s) if s == self.slot => Some("admit"),
            Event::Transfer(s, _) if s == self.slot => Some("transfer"),
            Event::Exit(s) if s == self.slot => Some("exit"),
            _ => None,
        });
        let before = previous.and_then(|d| d.after);
        let expected = event.unwrap_or(if before.is_some() { "move" } else { "wait" });
        if row.slot != self.slot
            || tick != self.first + self.decisions.len()
            || expected != row.event
            || (expected != "admit" && row.before != before)
            || row.after.is_some() != !matches!(expected, "wait" | "exit")
        {
            return Err(format!("Decision disagrees with trip at {tick}"));
        }
        self.decisions.push(row);
        Ok(())
    }

    fn write(&self, path: &Path) -> Result<Value, String> {
        if !self.decisions.last().is_some_and(|d| d.event == "exit") {
            return Err(format!("No final exit for slot {}", self.slot));
        }
        let mut output = BufWriter::new(File::create_new(path).map_err(|e| e.to_string())?);
        let mut digest = Sha256::new();
        let mut bytes = 0;
        let mut line = Vec::new();
        for (i, d) in self.decisions.iter().enumerate() {
            line.clear();
            serde_json::to_writer(&mut line, &d.row(self.first + i)).map_err(|e| e.to_string())?;
            line.push(b'\n');
            output.write_all(&line).map_err(|e| e.to_string())?;
            digest.update(&line);
            bytes += line.len();
        }
        output
            .flush()
            .and_then(|()| output.get_ref().sync_data())
            .map_err(|e| e.to_string())?;
        drop(output);
        let mut saved = File::open(path).map_err(|e| e.to_string())?;
        let mut check = Sha256::new();
        let mut block = vec![0; 64 * 1024];
        loop {
            let n = saved.read(&mut block).map_err(|e| e.to_string())?;
            if n == 0 {
                break;
            }
            check.update(&block[..n]);
        }
        let hash = digest.finalize();
        if hash != check.finalize() {
            return Err("Saved follow decisions changed".into());
        }
        use std::fmt::Write;
        let mut hex = String::new();
        for byte in hash {
            write!(hex, "{byte:02x}").map_err(|e| e.to_string())?;
        }
        Ok(
            json!({"birth":self.birth,"slot":self.slot,"matched":self.decisions.len(),
            "bytes":bytes,"sha256":hex}),
        )
    }
}

pub(super) fn save(dir: &Path, tracks: &[Track; 2]) -> Result<Value, String> {
    let west = tracks[0].write(&dir.join("west.jsonl"))?;
    let east = tracks[1].write(&dir.join("east.jsonl"))?;
    Ok(json!({"schema":"citiesspire.follow-day.v1","west":west,"east":east}))
}
