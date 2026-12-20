//! Developer-only comparative study. No storage engine is selected by this CLI.
#![forbid(unsafe_code)]

mod bench;
mod ecs;
mod image;
mod plain;
mod proof;
mod store;
#[cfg(test)]
mod tests;
mod traffic;
use serde_json::Value;
use std::path::Path;
use std::process::ExitCode;

fn number(v: &str, max: usize) -> Result<usize, String> {
    v.parse::<usize>()
        .ok()
        .filter(|n| *n <= max)
        .ok_or_else(|| format!("expected 0..{max}"))
}

fn execute(args: &[String]) -> Result<Value, String> {
    const USAGE: &str = "state-study --prove|--inject EVIDENCE_DIR or --bench|--bulk-first|--resident BACKEND ACTIVE COLD TICKS";
    if let [flag, path] = args {
        return match flag.as_str() {
            "--prove" | "--inject" => proof::prove(Path::new(path), flag == "--inject"),
            _ => Err(USAGE.into()),
        };
    }
    let [flag, name, a, c, t] = args else {
        return Err(USAGE.into());
    };
    if !matches!(flag.as_str(), "--bench" | "--bulk-first" | "--resident") {
        return Err(USAGE.into());
    }
    let active = number(a, 262_144)?;
    let cold = number(
        c,
        if flag == "--resident" {
            5_000_000
        } else {
            500_000
        },
    )?;
    let ticks = number(t, 4096)?;
    if active == 0 || ticks == 0 {
        return Err("active and ticks must be positive".into());
    }
    type Work = fn(&str, usize, usize, usize, &str) -> Result<Value, String>;
    let job: Work = match name.as_str() {
        "vec" => bench::bench::<plain::VecStore>,
        "columns" => bench::bench::<plain::ColumnStore>,
        "hecs" => bench::bench::<ecs::Hecs>,
        "bevy" => bench::bench::<ecs::Bevy>,
        _ => return Err(USAGE.into()),
    };
    job(name, active, cold, ticks, flag)
}
fn main() -> ExitCode {
    match execute(&std::env::args().skip(1).collect::<Vec<_>>()) {
        Ok(data) => {
            println!("{data}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
