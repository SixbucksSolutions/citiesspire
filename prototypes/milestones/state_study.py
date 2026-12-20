"""Repeated fresh-process comparisons of native state stores.

Peak memory is the process lifetime Windows working-set high water mark, including
startup and exports. Timing metrics retain the native phase boundaries. Reported
p99 is the median of trial p99 values, never a pooled tick percentile.
"""

import argparse
import ctypes
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
BACKENDS = ("vec", "columns", "hecs", "bevy")
DEFAULT_CASES = ((4096, 0, 128), (4096, 65536, 128))
TIMINGS = (
    "build_us",
    "sweep_us",
    "churn_us",
    "keyed_us",
    "traffic_us",
    "p99_us",
    "max_us",
    "snapshot_us",
    "restore_us",
)
RESIDENT_TIMINGS = ("build_us", "sweep_us", "churn_us")
RESIDENT_SEMANTIC = ("ledger", "people", "buildings")
SEMANTIC = ("digest", "bytes", "exits", "changes")


def build():
    """Discover Cargo's release artifact even with an overridden target path."""
    result = subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--frozen",
            "-p",
            "state-study",
            "--message-format=json",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        creationflags=WINDOW,
    )
    for line in result.stdout.splitlines():
        entry = json.loads(line)
        if entry.get("executable") and entry["target"]["name"] == "state-study":
            return Path(entry["executable"])
    raise RuntimeError("Missing state-study release executable")


def windows_peak(handle):
    """Query the retained child handle, valid even after process termination."""
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("faults", wintypes.DWORD),
            ("peak_working_set", ctypes.c_size_t),
            ("working_set", ctypes.c_size_t),
            ("peak_paged_pool", ctypes.c_size_t),
            ("paged_pool", ctypes.c_size_t),
            ("peak_nonpaged_pool", ctypes.c_size_t),
            ("nonpaged_pool", ctypes.c_size_t),
            ("pagefile", ctypes.c_size_t),
            ("peak_pagefile", ctypes.c_size_t),
        ]

    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not query(handle, ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    if counters.peak_working_set <= 0:
        raise RuntimeError("Missing process peak working set")
    return counters.peak_working_set


def invoke(command):
    """Drain bounded native output; retain process handle through memory query."""
    start = perf_counter_ns()
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=WINDOW,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError("State study process timed out") from None
        if process.returncode:
            raise RuntimeError(
                "State study process failed: " + stderr.decode(errors="replace")[:240]
            )
        # Popen retains its Windows handle until the object is destroyed.
        peak = (
            windows_peak(int(process._handle))  # pyright: ignore[reportAttributeAccessIssue]
            if sys.platform == "win32"
            else None
        )
    if len(stdout) > 1_048_576:
        raise ValueError("Oversized native result")
    return json.loads(stdout), peak, (perf_counter_ns() - start) // 1000


def validate(result, backend, case, *, resident=False):
    if not isinstance(result, dict):
        raise TypeError("Native result is not an object")
    if result.get("backend") != backend or result.get("passed") is not True:
        raise ValueError("Native backend or verification mismatch")
    for key, expected in zip(("active", "cold", "ticks"), case, strict=True):
        if type(result.get(key)) is not int or result[key] != expected:
            raise ValueError("Native case mismatch")
    fields = (
        (*RESIDENT_TIMINGS, *RESIDENT_SEMANTIC)
        if resident
        else (*TIMINGS, "bytes", "exits", "changes")
    )
    for key in fields:
        if type(result.get(key)) is not int or result[key] < 0:
            raise ValueError("Missing or invalid native measurement")
    if resident:
        if result["people"] + result["buildings"] != case[1]:
            raise ValueError("Incomplete cold population")
        return result
    if not isinstance(result.get("digest"), str) or not result["digest"]:
        raise ValueError("Missing native digest")
    if result["p99_us"] > result["max_us"]:
        raise ValueError("Invalid native percentile ordering")
    return result


def summarize(values):
    if not values or any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("Invalid trial measurements")
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def study(executable, cases=DEFAULT_CASES, trials=4, runner=invoke, *, resident=False):
    if type(trials) is not int or trials < 1:
        raise ValueError("Trials must be positive")
    if not cases or any(a < 1 or c < 0 or t < 1 for a, c, t in cases):
        raise ValueError("Cases require positive active/ticks and nonnegative cold")
    timings = RESIDENT_TIMINGS if resident else TIMINGS
    semantic = RESIDENT_SEMANTIC if resident else SEMANTIC
    records = []
    summaries = []
    for case_index, case in enumerate(cases):
        expected = None
        for trial in range(trials):
            offset = (trial + case_index) % len(BACKENDS)
            order = BACKENDS[offset:] + BACKENDS[:offset]
            for position, backend in enumerate(order):
                native, peak, elapsed = runner(
                    [
                        str(executable),
                        "--resident"
                        if resident
                        else "--bulk-first"
                        if trial % 2
                        else "--bench",
                        backend,
                        *(str(v) for v in case),
                    ]
                )
                native = validate(native, backend, case, resident=resident)
                identity = tuple(native[k] for k in semantic)
                if expected is None:
                    expected = identity
                elif identity != expected:
                    raise ValueError(
                        f"First state mismatch at {case} trial {trial + 1} {backend}: {expected!r} vs {identity!r}"
                    )
                records.append(
                    {
                        "case_index": case_index,
                        "trial": trial + 1,
                        "position": position + 1,
                        "native": native,
                        "peak_working_set_bytes": peak,
                        "process_elapsed_us": elapsed,
                    }
                )
        for backend in BACKENDS:
            selected = [
                r
                for r in records
                if r["case_index"] == case_index and r["native"]["backend"] == backend
            ]
            metrics: dict = {
                k: summarize([r["native"][k] for r in selected]) for k in timings
            }
            peaks = [r["peak_working_set_bytes"] for r in selected]
            metrics["peak_working_set_bytes"] = (
                summarize(peaks) if all(p is not None for p in peaks) else None
            )
            summaries.append(
                {"case": list(case), "backend": backend, "metrics": metrics}
            )
    return {
        "schema": "citiesspire.state-study.v001",
        "trials_per_backend_case": trials,
        "mode": "resident" if resident else "traffic",
        "memory_scope": "process lifetime peak Windows working set; unavailable elsewhere",
        "percentile_scope": "median and range of independent trial p99; not pooled ticks",
        "passed": True,
        "summaries": summaries,
        "trials": records,
    }


def prove(executable, runner=invoke):
    proof, _, _ = runner(
        [str(executable), "--prove", str(ROOT / "target" / "state-study-differences")]
    )
    if (
        not isinstance(proof, dict)
        or proof.get("schema") != "citiesspire.state-study.v001"
        or proof.get("passed") is not True
        or proof.get("exact_rows") != 1884
        or proof.get("workers") != [1, 2, 3, 4]
        or proof.get("checkpoint") != 9
    ):
        raise ValueError("Incomplete replay proof")
    for name in BACKENDS:
        claim = proof["claims"][name]
        if claim["stable_tiebreak"] != [0, 0] or len(claim["first_visitor"]) != 2:
            raise ValueError("Invalid claim outcome")
    return proof


def show(report):
    proof = report["proof"]
    print(
        f"Replay    {proof['exact_rows']:,} matching step comparisons across four layouts"
    )
    print(
        f"Restore   Step {proof['checkpoint']} with both lanes held    |    Worker counts 1, 2, 3, 4"
    )
    print("\nOne vacancy    /    insert A,B then B,A    /    winning slots")
    print("Storage        First visitor    Explicit tie-break")
    for name, claims in proof["claims"].items():
        print(f"{name:12}   {claims['first_visitor']!s:17}{claims['stable_tiebreak']}")
    resident = report["mode"] == "resident"
    print(
        "\nVerified population counts and sweep/churn checksum."
        if resident
        else "\nVerified final traffic digests, byte counts, exits and changes."
    )
    print("Median times in ms    /    Peak process working set in MiB")
    prior = None
    for row in report["summaries"]:
        metrics = row["metrics"]
        if row["case"] != prior:
            prior = row["case"]
            active, cold, ticks = prior
            print(f"\n{active:,} active    {cold:,} passive    {ticks} steps")
            headers = (
                ["Build", "Sweep", "Churn"]
                if resident
                else [
                    "Build",
                    "Sweep",
                    "Churn",
                    "Keyed",
                    "Bulk",
                    "Bulk p99",
                    "Bulk max",
                    "Save",
                    "Restore",
                ]
            )
            print("Storage    " + "".join(f"{h:>10}" for h in [*headers, "Peak MiB"]))
        timing = RESIDENT_TIMINGS if resident else TIMINGS
        values = "".join(f"{metrics[k]['median'] / 1000:10.3f}" for k in timing)
        peak = metrics["peak_working_set_bytes"]
        memory = f"{peak['median'] / 1048576:10.1f}" if peak else "       n/a"
        print(f"{row['backend']:11}{values}{memory}")
    if not resident:
        print(
            "Keyed and bulk are full runs. Tail columns summarize individual bulk steps."
        )
        print(
            "Save and restore use memory. Peak includes temporary comparison and snapshot data."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        nargs=3,
        type=int,
        action="append",
        metavar=("ACTIVE", "COLD", "TICKS"),
    )
    parser.add_argument("--trials", type=int, default=4)
    parser.add_argument("--executable", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--resident",
        action="store_true",
        help="Only populate and exercise resident components. Exclude traffic and snapshots.",
    )
    args = parser.parse_args()
    try:
        executable = args.executable or build()
        proof = prove(executable)
        report = study(
            executable,
            args.case or DEFAULT_CASES,
            args.trials,
            resident=args.resident,
        )
        report["proof"] = proof
        if args.output:
            with args.output.open("x", encoding="utf-8") as target:
                json.dump(report, target, indent=2)
                target.write("\n")
        show(report)
    except (
        KeyError,
        OSError,
        TypeError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as error:
        parser.exit(1, f"State study failed: {error}\n")


if __name__ == "__main__":
    main()
