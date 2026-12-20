"""Matched native scaling sweep. Keep comparison and launch work outside timed ticks."""

import argparse
import json
import math
import subprocess
import time
from itertools import pairwise
from pathlib import Path
from statistics import median

from intake_study import WINDOW, build
from native_scaling_host import host, invoke
from run_trace import default_directory
from sim_identity import json_bytes

FORMAT = "citiesspire.native-scaling.v1"
LOADS = (8, 32, 96)
TICKS = 90
STEPS = 12
ROWS = TICKS * STEPS
SECOND = 1_000_000_000
MODEL = "connected-merges-v1"


def check(exe, links, workers, *, directory=None, inject=False):
    folder = (
        Path(directory)
        if directory is not None
        else default_directory().parent / "native-scaling-differences"
    )
    folder.mkdir(parents=True, exist_ok=True)
    args = [exe, "--scale-check", str(links), str(workers), folder]
    if inject:
        args.append("--inject")
    started = time.perf_counter_ns()
    child = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=120,
        creationflags=WINDOW,
    )
    elapsed = time.perf_counter_ns() - started
    if (
        child.returncode not in (0, 1)
        or not child.stdout
        or len(child.stdout) > 1024 * 1024
    ):
        raise RuntimeError(
            "Native check failed: " + child.stderr.decode(errors="replace")[:180]
        )
    result = json.loads(child.stdout)
    if (
        result["passed"] is not (child.returncode == 0)
        or result["total"] != ROWS
        or (result["links"], result["workers"], result["injected"])
        != (links, workers, inject)
    ):
        raise ValueError("Inconsistent native replay report")
    if result["passed"]:
        if result["matched"] != ROWS or result["first"] is not None or inject:
            raise ValueError("Incomplete or undetected scaling comparison")
    elif not result["first"] or result["first"]["tick"] != result["matched"]:
        raise ValueError("Missing first mismatch")
    if inject:
        first = result["first"]
        result["expected_fault"] = (
            first["tick"] == 239
            and first["field"] == "state.sample.ledger[1]"
            and integer(first["expected"], 1)
            and first["actual"] == 0
        )
    result["elapsed_ns"] = elapsed
    return result


def trial(exe, links, workers):
    start = time.perf_counter_ns()
    data, peak, wall = invoke([exe, "--scale", str(links), str(workers)])
    client = time.perf_counter_ns() - start - wall
    if (
        data["model"],
        data["links"],
        data["workers"],
        data["seed"],
        data["ticks"],
        data["steps"],
    ) != (MODEL, links, workers, 42, TICKS, ROWS):
        raise ValueError("Unexpected native case")
    metrics = data["timing"]
    metrics.update(
        peak_bytes=peak,
        process_ns=wall,
        client_ns=client,
        transfers=data["worker_transfers"],
        shifted=data["shifted"],
        changing=data["changing"],
    )
    return data["traffic"], metrics


def integer(x, low=0):
    return type(x) is int and x >= low


def validate_traffic(links, traffic):
    ledger = traffic["ledger"]
    if len(ledger) != TICKS:
        raise ValueError("Missing traffic counts")
    for row in ledger:
        if len(row) != 8 or not all(integer(n) for n in row):
            raise ValueError("Bad traffic counts")
        requested, active, offmap, exited, queued, transfers, _, _ = row
        if (
            requested != active + offmap + exited
            or requested > links * 30
            or not offmap <= queued <= active + offmap
            or transfers > requested
        ):
            raise ValueError("Unbalanced native traffic")
    fields = (
        "requested",
        "active",
        "offmap",
        "completed",
        "queued",
        "transfers",
        "denied",
        "updates",
    )
    if (
        [traffic[k] for k in fields] != ledger[-1]
        or traffic["requested"] != links * 30
        or traffic["peak_active"] != max(r[1] for r in ledger)
        or traffic["transfers"] != links * 5
        or traffic["updates"] <= 0
        or traffic["denied"] <= 0
    ):
        raise ValueError("Invalid traffic totals")


def validate(report):
    if report["schema"] != FORMAT or report["model"] != MODEL:
        raise ValueError("Unsupported native scaling report")
    counts = report["workers"]
    host_info = report["host"]
    if (
        not counts
        or not integer(host_info["worker_limit"], 1)
        or not all(integer(x, 1) for x in counts)
        or len(counts) > 64
        or counts != list(range(1, len(counts) + 1))
        or len(counts) > host_info["worker_limit"]
    ):
        raise ValueError("Invalid worker range")
    n = report["repeats"]
    if not integer(n, 1) or n > 31 or len(report["rows"]) != len(counts) * len(LOADS):
        raise ValueError("Incomplete sweep")
    for size in LOADS:
        validate_traffic(size, report["traffic"][str(size)])
    for row, (size, count) in zip(
        report["rows"], ((size, k) for size in LOADS for k in counts), strict=True
    ):
        if (row["links"], row["workers"]) != (size, count) or len(row["trials"]) != n:
            raise ValueError("Missing or duplicate configuration")
        proof = row["proof"]
        if not integer(proof["bytes"], 1) or not integer(proof["elapsed_ns"], 1):
            raise ValueError("Invalid comparison cost")
        if (
            proof["passed"] is not True
            or proof["matched"] != ROWS
            or proof["total"] != ROWS
            or proof["first"] is not None
            or proof["injected"] is not False
            or (proof["links"], proof["workers"]) != (size, count)
        ):
            raise ValueError("Unverified traffic configuration")
        for t in row["trials"]:
            times = t["tick_ns"]
            traffic = report["traffic"][str(size)]
            if not all(
                integer(t[k])
                for k in (
                    "elapsed_ns",
                    "dispatch_ns",
                    "commit_ns",
                    "process_ns",
                    "transfers",
                    "changing",
                    "shifted",
                )
            ):
                raise ValueError("Invalid timing or counter type")
            if (
                t["changing"] > t["shifted"]
                or t["shifted"] > traffic["peak_active"]
                or t["transfers"] > traffic["transfers"]
                or (count == 1 and (t["shifted"] or t["transfers"]))
                or (
                    count > 1
                    and (t["shifted"] != traffic["ledger"][19][1] or not t["transfers"])
                )
            ):
                raise ValueError("Invalid ownership counters")
            if (
                len(times) != TICKS
                or not all(integer(x, 1) for x in times)
                or sum(times) != t["elapsed_ns"]
                or sum(times) != t["dispatch_ns"] + t["commit_ns"]
                or t["process_ns"] < sum(times)
                or not integer(t["client_ns"])
                or len(t["worker_ns"]) != count
                or not all(integer(x) for x in t["worker_ns"])
                or sum(x > 0 for x in t["worker_ns"]) < min(count, size)
                or (t["peak_bytes"] is not None and not integer(t["peak_bytes"], 1))
            ):
                raise ValueError("Invalid timing sample")
            if (t["transfers"], t["shifted"], t["changing"]) != tuple(
                row["trials"][0][k] for k in ("transfers", "shifted", "changing")
            ):
                raise ValueError("Unstable ownership counters")
    return report


def summarize(row, traffic):
    """Use a median rate, but show the actual worst tick and highest process peak."""
    trials = row["trials"]
    elapsed = median(t["elapsed_ns"] for t in trials)
    times = sorted(x for t in trials for x in t["tick_ns"])
    peaks = [t["peak_bytes"] for t in trials]
    worst = max(
        (ns, i + 1, k)
        for i, t in enumerate(trials)
        for k, ns in enumerate(t["tick_ns"])
    )
    return {
        "workers": row["workers"],
        "links": row["links"],
        "rate": TICKS * SECOND / elapsed,
        "throughput": traffic["updates"] * SECOND / elapsed,
        "median_ms": elapsed / 1e6,
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1] / 1e6,
        "worst_ms": worst[0] / 1e6,
        "worst_trial": worst[1],
        "worst_tick": worst[2],
        "peak_mib": max(peaks) / 1048576 if None not in peaks else None,
        "client_ms": median(t["client_ns"] for t in trials) / 1e6,
        "outside_ms": median(t["process_ns"] - t["elapsed_ns"] for t in trials) / 1e6,
        "dispatch_ms": median(t["dispatch_ns"] for t in trials) / 1e6,
        "commit_ms": median(t["commit_ns"] for t in trials) / 1e6,
        "transfers": trials[0]["transfers"],
        "changing": trials[0]["changing"],
        "shifted": trials[0]["shifted"],
        "matched": row["proof"]["matched"],
    }


def series(report, links):
    traffic = report["traffic"][str(links)]
    rows = [summarize(row, traffic) for row in report["rows"] if row["links"] == links]
    for r in rows:
        r["speedup"] = r["rate"] / rows[0]["rate"]
    return rows


def best(rows):
    return max(rows, key=lambda r: r["rate"])


def first_dip(rows):
    return next(
        (b for a, b in pairwise(rows) if b["rate"] <= a["rate"]),
        None,
    )


def sweep(*, repeats=5, limit=None, exe=None, directory=None):
    machine = host()
    if (
        not integer(repeats, 1)
        or repeats > 31
        or (
            limit is not None
            and (not integer(limit, 1) or limit > machine["worker_limit"])
        )
    ):
        raise ValueError("Invalid repeats or worker limit")
    counts = list(range(1, (limit or machine["worker_limit"]) + 1))
    exe = exe or build()
    cases = {
        (s, n): {"links": s, "workers": n, "trials": []} for s in LOADS for n in counts
    }
    traffic = {}
    # Verify independently before timing. This keeps the extra producer,
    # byte buffers and JSON encoder out of the measured process footprint.
    for (size, count), row in cases.items():
        proof = check(exe, size, count, directory=directory)
        if not proof["passed"]:
            raise ValueError(
                f"Stopped at {size} links / {count} workers: {proof['first']}"
            )
        data = proof.pop("traffic")
        if traffic.setdefault(str(size), data) != data:
            raise ValueError("Traffic changed across worker counts")
        row["proof"] = proof
    # Rotate both loads and starting worker count and alternate direction.
    for i in range(repeats):
        offset = i * len(counts) // repeats
        order = counts[offset:] + counts[:offset]
        if i % 2:
            order.reverse()
        for j, count in enumerate(order):
            for k in range(len(LOADS)):
                size = LOADS[(i + j + k) % len(LOADS)]
                data, metrics = trial(exe, size, count)
                if data != traffic[str(size)]:
                    raise ValueError(
                        f"Unmatched measured ledger for {size} links / {count} workers"
                    )
                cases[size, count]["trials"].append(metrics)
    return validate(
        {
            "schema": FORMAT,
            "model": MODEL,
            "workers": counts,
            "repeats": repeats,
            "host": machine,
            "traffic": traffic,
            "rows": list(cases.values()),
        }
    )


def load(path):
    with Path(path).open("rb") as f:
        raw = f.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("Oversized scaling report")
    return validate(json.loads(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", type=Path, required=True, help="New file for the full sample set"
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument(
        "--limit", type=int, help="Test workers from one to this available count"
    )
    args = parser.parse_args()
    report = sweep(repeats=args.repeats, limit=args.limit)
    with args.report.open("xb") as out:
        out.write(json_bytes(report) + b"\n")
    for size in LOADS:
        rows = series(report, size)
        dip = first_dip(rows)
        print(
            f"{size} links: best {best(rows)['workers']} workers, {best(rows)['speedup']:.2f}x vs one, first flat or slower {dip['workers'] if dip else 'none'}"
        )


if __name__ == "__main__":
    main()
