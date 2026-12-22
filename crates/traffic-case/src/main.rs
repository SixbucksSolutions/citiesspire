//! Stream one canonical UTF-8 report. A reference file is never simulation input.
#![forbid(unsafe_code)]

use citiesspire_traffic_trip::TripProposal;
use serde_core::Serialize;
use serde_json::ser::{CompactFormatter, Formatter};
use std::env;
use std::ffi::OsStr;
use std::fs::File;
use std::io::{self, BufWriter, Read, Write};
use std::path::Path;
use std::process::ExitCode;
use uuid::Uuid;

mod commute;
mod handoff;
mod replay;
mod restore;
mod scaling;
mod trace;

const HELP: &str = "traffic-case FILE [--check REFERENCE.json]\ntraffic-case FILE --queue [--drain] [--motion NEW.jsonl]\ntraffic-case FILE --merge\ntraffic-case FILE --spillback open|held\ntraffic-case FILE --diversion original|detour|isolated\ntraffic-case --passing|--weave [--seed N]\ntraffic-case PLAN --stream 1|2\ntraffic-case PLAN --replay OTHER_PLAN NEW_DIRECTORY\ntraffic-case --full-day NEW_DIR\ntraffic-case --full-day-plan FILE NEW_DIR\ntraffic-case --follow-day NEW_DIR WEST_SLOT EAST_SLOT\ntraffic-case --policy-day mandatory|all|mixed|toggle NEW_DIR [WEST_SLOT]\ntraffic-case --morning-peak NEW_DIR\ntraffic-case --commute-check NEW_DIR\ntraffic-case --commute-verify CASE_DIR NEW_RESULT_DIR\ntraffic-case --commute-run 1|2 NEW_JSONL [--save NEW_CHECKPOINT | --resume CHECKPOINT]\ntraffic-case --trace-check 1|2 NEW_DIR\ntraffic-case --trace-run sync|queued|sync_slow|slow|failed 1|2 NEW_JSONL\ntraffic-case --scale LINKS WORKERS\ntraffic-case --scale-check LINKS WORKERS EXISTING_DIR [--inject]\ntraffic-case --corridor open|held 1|2\ntraffic-case --save-corridor STEP NEW_FILE\ntraffic-case --resume-corridor FILE [--delay-gate]\ntraffic-case --compare-suffix REFERENCE CANDIDATE FIRST END NEW_DIR\ntraffic-case --restore-check NEW_DIR\ntraffic-case --workday 1|2 [--seed N]\ntraffic-case --trip-plan 1|2 [--seed N]\ntraffic-case --committed-trips 1|2 [--seed N]\ntraffic-case --handoff one|fixed|shifted [--seed N] [--audit NEW_FILE]\ntraffic-case --handoff-check NEW_DIRECTORY [--seed N]\ntraffic-case --probe\ntraffic-case --recording-ids\ntraffic-case --notices";

/// v2 uses Python's shortest decimal with scientific notation below 1e-4
/// and two digits for small exponents. Keep the underlying f64 unchanged.
struct TurnFormat;

impl Formatter for TurnFormat {
    fn write_f64<W: ?Sized + Write>(&mut self, writer: &mut W, value: f64) -> io::Result<()> {
        if value.abs() > 0.0 && value.abs() < 1e-4 {
            let scientific = format!("{value:e}");
            let (mantissa, exponent) = scientific
                .split_once('e')
                .ok_or_else(|| io::Error::other("Missing decimal exponent"))?;
            let power = exponent.parse::<i32>().map_err(io::Error::other)?;
            write!(writer, "{mantissa}e{power:+03}")
        } else {
            CompactFormatter.write_f64(writer, value)
        }
    }
}

fn write_records(records: Vec<serde_json::Value>) -> Result<(), String> {
    let mut output = BufWriter::new(io::stdout().lock());
    write_turns(&mut output, records)
}

fn write_turn(output: &mut impl Write, record: &serde_json::Value) -> Result<(), String> {
    record
        .serialize(&mut serde_json::Serializer::with_formatter(
            &mut *output,
            TurnFormat,
        ))
        .map_err(|e| e.to_string())?;
    output.write_all(b"\n").map_err(|e| e.to_string())
}

fn write_turns(output: &mut impl Write, records: Vec<serde_json::Value>) -> Result<(), String> {
    for record in records {
        write_turn(output, &record)?;
    }
    output.flush().map_err(|e| e.to_string())
}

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

fn full_day_plan(file: &Path, dir: &Path) -> Result<serde_json::Value, String> {
    // Fail early before reading a large plan. The engine also creates the
    // directory exclusively after validation, in case it appears meanwhile.
    if dir.try_exists().map_err(|e| e.to_string())? {
        return Err("Full-day output already exists".into());
    }
    // The shared line reader caps each read at 256 KiB. Bound retries too.
    let mut remaining = 128 * 1024 * 1024_usize;
    let proposals = traffic_case::stream_compare::lines(file)?
        .enumerate()
        .map(|(index, line)| {
            let parse = |bytes: Vec<u8>| {
                remaining = remaining
                    .checked_sub(bytes.len())
                    .ok_or("Plan exceeds 128 MiB")?;
                TripProposal::from_value(&traffic_case::input::parse(&bytes)?)
            };
            line.and_then(parse)
                .map_err(|e| format!("Trip plan line {}: {e}", index + 1))
        });
    traffic_case::day::check_proposals(dir, proposals)
}

fn execute() -> Result<(), String> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let result = match args.as_slice() {
        [flag] if flag == "--help" || flag == "-h" => {
            println!("{HELP}");
            return Ok(());
        }
        [flag, options @ ..]
            if flag == "--full-day"
                || flag == "--full-day-plan"
                || flag == "--follow-day"
                || flag == "--policy-day" =>
        {
            let slot = |s: &OsStr| {
                s.to_str()
                    .and_then(|v| v.parse::<u32>().ok())
                    .ok_or("Invalid directional slot")
            };
            let summary = match options {
                [file, dir] if flag == "--full-day-plan" => {
                    full_day_plan(Path::new(file), Path::new(dir))?
                }
                [dir] if flag == "--full-day" => {
                    traffic_case::day::check(std::path::Path::new(dir))?
                }
                [dir, west, east] if flag == "--follow-day" => traffic_case::day::follow_day(
                    std::path::Path::new(dir),
                    [slot(west)?, slot(east)?],
                )?,
                [mode, dir, selected @ ..] if flag == "--policy-day" && selected.len() <= 1 => {
                    traffic_case::day::policy_day(
                        std::path::Path::new(dir),
                        mode.to_str().ok_or(HELP)?,
                        selected.first().map(|s| slot(s)).transpose()?,
                    )?
                }
                _ => return Err(HELP.into()),
            };
            emit(&mut io::stdout().lock(), &summary)?;
            if summary["cleared"] != true {
                return Err("Safety cutoff before final clearance. Inspect summary.json.".into());
            }
            return Ok(());
        }
        [flag, dir] if flag == "--morning-peak" => {
            traffic_case::peak::check(std::path::Path::new(dir))?
        }
        [flag, ..]
            if matches!(
                flag.to_str(),
                Some(
                    "--save-corridor"
                        | "--resume-corridor"
                        | "--compare-suffix"
                        | "--restore-check"
                )
            ) =>
        {
            return restore::execute(&args);
        }
        [flag, ..]
            if matches!(
                flag.to_str(),
                Some("--commute-run" | "--commute-check" | "--commute-verify")
            ) =>
        {
            return commute::execute(&args);
        }
        [flag, ..] if flag == "--trace-check" || flag == "--trace-run" => {
            return trace::execute(&args);
        }
        [flag, ..] if flag == "--scale" || flag == "--scale-check" => {
            return scaling::execute(&args);
        }
        [flag] if flag == "--notices" => {
            print!(
                "{}\n{}",
                include_str!("../../../LICENSE"),
                include_str!("../../../THIRD_PARTY_NOTICES.txt")
            );
            return Ok(());
        }
        [flag, mode, workers] if flag == "--corridor" => {
            let workers = match workers.to_str() {
                Some("1") => 1,
                Some("2") => 2,
                _ => return Err(HELP.into()),
            };
            return write_records(traffic_case::merge::corridor::run(
                mode.to_str().ok_or(HELP)?,
                workers,
            )?);
        }
        [flag, arguments @ ..]
            if flag == "--workday" || flag == "--trip-plan" || flag == "--committed-trips" =>
        {
            let [workers, options @ ..] = arguments else {
                return Err(HELP.into());
            };
            let workers = match workers.to_str() {
                Some("1") => 1,
                Some("2") => 2,
                _ => return Err(HELP.into()),
            };
            let seed = match options {
                [] => 42,
                [key, value] if key == "--seed" => value
                    .to_str()
                    .ok_or("Invalid seed")?
                    .parse::<i64>()
                    .map_err(|_| "Invalid seed")?,
                _ => return Err(HELP.into()),
            };
            let mut out = BufWriter::new(io::stdout().lock());
            if flag == "--trip-plan" {
                traffic_case::workday::proposals(seed, workers, |p| emit(&mut out, &p.to_value()))?;
            } else if flag == "--committed-trips" {
                traffic_case::workday::committed_trips(seed, workers, |p| {
                    emit(&mut out, &p.to_value())
                })?;
            } else {
                traffic_case::workday::run(seed, workers, |request| {
                    emit(&mut out, &request.record())
                })?;
            }
            return out.flush().map_err(|e| e.to_string());
        }
        [flag, policy, options @ ..] if flag == "--handoff" => {
            return handoff::single(policy, options);
        }
        [flag, root, options @ ..] if flag == "--handoff-check" => {
            return handoff::check(root, options);
        }
        [flag] if flag == "--probe" => traffic_case::merge_probe(),
        [file, flag, count] if flag == "--stream" => return replay::export(file, count),
        [file, flag, other, output] if flag == "--replay" => {
            return replay::check(file, other, output);
        }
        [file, flag, options @ ..] if flag == "--queue" => return queue(file, options),
        [file, flag, mode] if flag == "--spillback" => {
            let data = read(file, traffic_case::input::LIMIT)?;
            return write_records(traffic_case::merge::spillback(
                &data,
                mode.to_str().ok_or("Invalid mode")?,
            )?);
        }
        [file, flag, mode] if flag == "--diversion" => {
            let data = read(file, traffic_case::input::LIMIT)?;
            return write_records(traffic_case::merge::diversion(
                &data,
                mode.to_str().ok_or("Invalid mode")?,
            )?);
        }
        [file, flag] if flag == "--merge" => {
            let data = read(file, traffic_case::input::LIMIT)?;
            return write_records(traffic_case::merge::run(&data)?);
        }
        [flag, options @ ..] if flag == "--passing" || flag == "--weave" => {
            use traffic_case::merge::{Experiment, compare_lanes};
            let seed = match options {
                [] => 42,
                [key, n] if key == "--seed" => n
                    .to_str()
                    .and_then(|s| s.parse::<i64>().ok())
                    .ok_or("Invalid seed")?,
                _ => return Err(HELP.into()),
            };
            let case = if flag == "--passing" {
                Experiment::Passing
            } else {
                Experiment::Weave
            };
            return write_records(compare_lanes(case, seed)?);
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tiny_speeds_retain_the_v2_decimal_convention() -> Result<(), String> {
        let mut bytes = Vec::new();
        let row = serde_json::json!([0.0, 5.4e-6, 1.42e-5, -0.00001, 0.0001, "5.4e-6"]);
        row.serialize(&mut serde_json::Serializer::with_formatter(
            &mut bytes, TurnFormat,
        ))
        .map_err(|e| e.to_string())?;
        assert_eq!(bytes, br#"[0.0,5.4e-06,1.42e-05,-1e-05,0.0001,"5.4e-6"]"#);
        Ok(())
    }
}
