"""Measure local traffic capacity and verify the published turn bytes."""

import argparse
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from uuid import uuid7

from run_trace import default_directory
from scaling_corridor import STEPS, TICKS, VARIANTS
from scaling_workers import LocalTeam
from sim_identity import json_bytes, typed_id

TARGETS = (1, 2, 4)
SECOND = 1_000_000_000
FORMAT = "citiesspire.local-scaling.v1"


def hardware():
    """Local report only. No computer name, username, network or device IDs."""
    info = {
        "cpu": platform.processor() or platform.machine(),
        "physical_cores": None,
        "logical_processors": os.cpu_count(),
        "available_processors": os.process_cpu_count(),
        "system": platform.system(),
        "python": platform.python_version(),
    }
    if sys.platform == "win32":
        try:
            command = "Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores | ConvertTo-Json -Compress"
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    command,
                ],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=8,
                check=True,
            )
            model = json.loads(result.stdout)
            processors = model if isinstance(model, list) else [model]
            info.update(
                cpu=processors[0]["Name"].strip(),
                physical_cores=sum(int(p["NumberOfCores"]) for p in processors),
            )
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
        ):
            # Restricted hosts can still report the CPUID brand string.
            import winreg

            try:
                with winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
                ) as cpu:
                    info["cpu"] = winreg.QueryValueEx(cpu, "ProcessorNameString")[
                        0
                    ].strip()
            except OSError:
                pass
    return info


def p95(samples):
    return sorted(samples)[math.ceil(0.95 * len(samples)) - 1]


def pacing(times, rate):
    """Ceiling with a fixed real-time slot per turn and no catch-up."""
    budget = SECOND // rate
    return {
        "budget_ms": budget / 1e6,
        "overruns": sum(d > budget for d in times),
        "p95_met": p95(times) <= budget,
        "capped_rate": len(times) * SECOND / sum(max(budget, d) for d in times),
    }


def summary(samples, load, count, difference):
    times = [s["elapsed_ns"] for s in samples]
    worst = max(samples, key=lambda s: s["elapsed_ns"])
    elapsed = sum(times) / SECOND
    last = samples[-1]
    return {
        "pairs": load,
        "junctions": 2 * load,
        "workers": count,
        "ticks": len(samples),
        "first_difference": difference,
        "matched": sum(s["match"] for s in samples),
        "median_ms": median(times) / 1e6,
        "p95_ms": p95(times) / 1e6,
        "worst": worst,
        "ticks_per_second": len(times) / elapsed,
        "peak_active": max(s["active"] for s in samples),
        "mean_active": sum(s["active"] for s in samples) / len(samples),
        "peak_queue": max(s["queued"] for s in samples),
        "vehicle_ticks_per_second": sum(s["active"] for s in samples) / elapsed,
        "trips_per_second": last["completed"] / elapsed,
        "completed": last["completed"],
        "requested": last["requested"],
        "successful": last["successful"],
        "unfinished": last["requested"] - last["completed"],
        "transfers": last["transfers"],
        "targets": {str(speed): pacing(times, speed) for speed in TARGETS}
        if not difference
        else {},
        "samples": samples,
    }


def limits(rows):
    """Keep worker counts separate. A mismatch invalidates that measurement."""
    result = []
    for workers in sorted({r["workers"] for r in rows}):
        group = sorted(
            (r for r in rows if r["workers"] == workers), key=lambda r: r["pairs"]
        )
        for speed in TARGETS:
            last = None
            status = "largest tested"
            row = group[0]
            for row in group:
                if row["first_difference"]:
                    status = "diverged"
                    break
                if not row["targets"][str(speed)]["p95_met"]:
                    status = "first miss"
                    break
                last = row["pairs"]
            result.append(
                {
                    "workers": workers,
                    "target": speed,
                    "status": status,
                    "pairs": row["pairs"],
                    "peak_active": row["peak_active"],
                    "last_pass": last,
                    "p95_ms": row["p95_ms"],
                }
            )
    return result


def first_byte(a, b, tick):
    i = next(
        (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y),
        min(len(a), len(b)),
    )
    return {
        "tick": tick,
        "byte": i,
        "reference": a[i] if i < len(a) else None,
        "candidate": b[i] if i < len(b) else None,
    }


def save_mismatch(a, b, tick, *, root=None):
    """Retain just the first divergent pair per trial, outside run timings."""
    difference = first_byte(a, b, tick)
    parent = (
        Path(root)
        if root is not None
        else default_directory().parent / "scaling-differences"
    )
    folder = parent / typed_id("difference", uuid7())
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "reference.jsonl").write_bytes(a)
    (folder / "candidate.jsonl").write_bytes(b)
    difference["evidence"] = str(folder)
    return difference


def _trial(
    team,
    seed,
    load,
    workers,
    ticks,
    reference,
    *,
    capture=None,
    pace=None,
    progress=None,
    cancel=None,
):
    setup = time.perf_counter_ns()
    team.reset(seed, load, workers)
    setup_ns = time.perf_counter_ns() - setup
    samples = []
    reference.seek(0)
    difference = None
    measured_start = time.perf_counter_ns()
    for tick in range(1, ticks + 1):
        if cancel is not None and cancel.is_set():
            raise InterruptedError("Scaling run cancelled")
        start = time.perf_counter_ns()
        line, sample = team.advance()
        if workers == 1 and pace is None:
            reference.write(line)
            if capture:
                capture(load, line, sample)
            sample["match"] = True
        else:
            baseline = reference.readline()
            sample["match"] = line == baseline
            if not sample["match"] and difference is None:
                difference = save_mismatch(baseline, line, tick)
        samples.append(sample)
        if progress:
            progress(load, workers, tick, pace)
        if pace:
            remaining = SECOND // pace - (time.perf_counter_ns() - start)
            if remaining > 0:
                time.sleep(remaining / SECOND)
    spent = time.perf_counter_ns() - measured_start
    row = summary(samples, load, workers, difference)
    row["setup_ms"] = setup_ns / 1e6
    if pace:
        row["paced_target"] = pace
        row["achieved"] = ticks * SECOND / spent
    return row


def sweep(
    seed=42,
    *,
    loads=(16, 32, 64),
    workers=(4, 16),
    ticks=TICKS,
    pace=False,
    progress=None,
    capture=None,
    cancel=None,
):
    """Compare multiple local process counts against fresh single-worker baselines."""
    counts = sorted(set(workers) | {1})
    sizes = sorted(set(loads))
    if not sizes or min(sizes) < 1 or max(sizes) > 1024 or not 1 <= ticks <= TICKS:
        raise ValueError("Choose 1–1024 corridor pairs and 1–90 measured ticks")
    if len(counts) < 2 or counts[0] != 1 or counts[-1] > min(32, sizes[0]):
        raise ValueError("Choose 2–32 processes, no more than the smallest load")
    report = {
        "schema": FORMAT,
        "seed": seed,
        "hardware": hardware(),
        "variants": VARIANTS,
        "steps_per_tick": STEPS,
        "ticks": ticks,
        "loads": sizes,
        "workers": counts,
        "rows": [],
        "paced": [],
    }
    with LocalTeam() as team:
        for load in sizes:
            with tempfile.TemporaryFile(mode="w+b") as reference:
                for count in counts:
                    row = _trial(
                        team,
                        seed,
                        load,
                        count,
                        ticks,
                        reference,
                        progress=progress,
                        cancel=cancel,
                        capture=capture,
                    )
                    report["rows"].append(row)
                if (
                    pace
                    and load == sizes[-1]
                    and not any(r["first_difference"] for r in report["rows"])
                ):
                    fastest = min(
                        report["rows"][-len(counts) :], key=lambda r: r["p95_ms"]
                    )
                    for rate in TARGETS:
                        result = _trial(
                            team,
                            seed,
                            load,
                            fastest["workers"],
                            ticks,
                            reference,
                            pace=rate,
                            progress=progress,
                            cancel=cancel,
                        )
                        report["paced"].append(
                            {
                                k: result[k]
                                for k in (
                                    "pairs",
                                    "workers",
                                    "ticks",
                                    "paced_target",
                                    "achieved",
                                    "matched",
                                    "first_difference",
                                )
                            }
                        )
    report["limits"] = limits(report["rows"])
    all_rows = report["rows"] + report["paced"]
    report["identical"] = not any(r["first_difference"] for r in all_rows)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--loads", type=int, nargs="+", default=[16, 32, 64], metavar="PAIRS"
    )
    parser.add_argument("--workers", type=int, nargs="+", default=[4, 16])
    parser.add_argument("--ticks", type=int, default=TICKS)
    parser.add_argument(
        "--pace",
        action="store_true",
        help="Also run real 1x, 2x and 4x pacing on the highest load",
    )
    parser.add_argument("--output", type=Path, help="write JSON report to a new file")
    parser.add_argument(
        "--turns",
        type=Path,
        help="retain each load's canonical reference turns in a new folder",
    )
    args = parser.parse_args()
    try:

        def progress(load, count, tick, rate):
            if tick == args.ticks:
                print(
                    f"{load} pairs, {count} workers, {rate or 'uncapped'}",
                    file=sys.stderr,
                    flush=True,
                )

        def retain(load, line, _sample):
            with (args.turns / f"pairs-{load}.jsonl").open("ab") as stream:
                stream.write(line)

        if args.turns:
            args.turns.mkdir(parents=True, exist_ok=False)
        if args.output and args.output.exists():
            parser.error("choose a new output file")
        result = sweep(
            args.seed,
            loads=args.loads,
            workers=args.workers,
            ticks=args.ticks,
            pace=args.pace,
            progress=progress,
            capture=retain if args.turns else None,
        )
        data = json_bytes(result) + b"\n"
        if args.output:
            with args.output.open("xb") as output:
                output.write(data)
        else:
            sys.stdout.buffer.write(data)
        return 0 if result["identical"] else 1
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
