//! Stream one canonical UTF-8 report. A reference file is never simulation input.
#![forbid(unsafe_code)]

use std::env;
use std::ffi::OsStr;
use std::fs::File;
use std::io::{self, BufWriter, Read, Write};
use std::process::ExitCode;
use uuid::Uuid;

const HELP: &str = "traffic-case FILE [--check REFERENCE.json]\ntraffic-case FILE --queue [--drain] [--motion NEW.jsonl]\ntraffic-case FILE --merge\ntraffic-case --probe\ntraffic-case --recording-ids\ntraffic-case --notices";

fn emit(out: &mut impl Write, record: &serde_json::Value) -> Result<(), String> {
    serde_json::to_writer(&mut *out, record).map_err(|e| e.to_string())?;
    out.write_all(b"\n").map_err(|e| e.to_string())
}

fn queue(file: &OsStr, options: &[std::ffi::OsString]) -> Result<(), String> {
    let drain = options.first().is_some_and(|arg| arg == "--drain");
    let path = match &options[usize::from(drain)..] {
        [] => None,
        [flag, path] if flag == "--motion" => Some(path),
        _ => return Err(HELP.into()),
    };
    let mut simulation =
        traffic_case::queue::Queue::load(&read(file, traffic_case::input::LIMIT)?)?;
    let mut output = BufWriter::new(io::stdout().lock());
    let mut motion = path
        .map(File::create_new)
        .transpose()
        .map_err(|e| e.to_string())?
        .map(BufWriter::new);
    while let Some(turn) = simulation.advance(drain)? {
        emit(&mut output, &turn)?;
        if let Some(stream) = &mut motion {
            for frame in simulation.motion_frames() {
                emit(stream, &frame)?;
            }
        }
    }
    if let Some(stream) = &mut motion {
        stream.flush().map_err(|e| e.to_string())?;
    }
    output.flush().map_err(|e| e.to_string())
}

fn read(path: &OsStr, limit: usize) -> Result<Vec<u8>, String> {
    let mut bytes = Vec::new();
    File::open(path)
        .map_err(|e| format!("Cannot open file: {e}"))?
        .take(limit as u64 + 1)
        .read_to_end(&mut bytes)
        .map_err(|e| e.to_string())?;
    if bytes.len() > limit {
        return Err("File exceeds size limit".into());
    }
    Ok(bytes)
}

fn execute() -> Result<(), String> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let result = match args.as_slice() {
        [flag] if flag == "--help" || flag == "-h" => {
            println!("{HELP}");
            return Ok(());
        }
        [flag] if flag == "--notices" => {
            print!(
                "{}\n{}",
                include_str!("../../../LICENSE"),
                include_str!("../../../THIRD_PARTY_NOTICES.txt")
            );
            return Ok(());
        }
        [flag] if flag == "--probe" => traffic_case::merge_probe(),
        [file, flag, options @ ..] if flag == "--queue" => return queue(file, options),
        [file, flag] if flag == "--merge" => {
            let data = read(file, traffic_case::input::LIMIT)?;
            let mut output = BufWriter::new(io::stdout().lock());
            for record in traffic_case::merge::run(&data)? {
                emit(&mut output, &record)?;
            }
            return output.flush().map_err(|e| e.to_string());
        }
        // Host-only. Never attach these values to the deterministic case report.
        [flag] if flag == "--recording-ids" => serde_json::json!({
            "session_id": format!("session_{}", Uuid::now_v7()),
            "run_id": format!("run_{}", Uuid::now_v7()),
        }),
        [file] => traffic_case::initial_state(&read(file, traffic_case::input::LIMIT)?)?,
        [file, flag, _] if flag == "--check" => {
            traffic_case::initial_state(&read(file, traffic_case::input::LIMIT)?)?
        }
        _ => return Err(HELP.into()),
    };
    let mut data = serde_json::to_vec(&result).map_err(|e| e.to_string())?;
    data.push(b'\n');
    if let [_, _, reference] = args.as_slice() {
        let expected = read(reference, 1024 * 1024)?;
        if data != expected {
            let byte = data
                .iter()
                .zip(&expected)
                .position(|(a, b)| a != b)
                .unwrap_or(data.len().min(expected.len()));
            return Err(format!("First difference at byte {byte} (zero-based)"));
        }
        eprintln!("Matched {} bytes", data.len());
    }
    io::stdout()
        .lock()
        .write_all(&data)
        .map_err(|e| e.to_string())
}

fn main() -> ExitCode {
    match execute() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("traffic-case: {error}");
            ExitCode::FAILURE
        }
    }
}
