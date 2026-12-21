"""Read trace timing evidence after Rust has stopped and joined its writer."""

import hashlib
import json
from pathlib import Path

from native_commute_study import (
    FULL_BYTES,
    LAST,
    PREFIX_BYTES,
    TURN_DIGEST,
    matches,
    read_bytes,
)

TOTAL = LAST + 1
FAILED_AT = 419
MAX_LINES = 4096
MAX_BYTES = 16 * 1024 * 1024
MODES = ("queued", "slow", "failed")
FILES = ("sync", "sync_slow", *MODES)
COSTS = (
    "native_ns",
    "encode_ns",
    "enqueue_ns",
    "audit_ns",
    "write_ns",
    "flush_ns",
    "drain_ns",
    "loop_ns",
    "total_ns",
)


def integer(x):
    return type(x) is int and 0 <= x < 2**63


def require(valid, problem):
    if not valid:
        raise ValueError(problem)


def times(row, samples):
    require(all(integer(row[k]) for k in COSTS), "Invalid clock")
    for index, key in enumerate(COSTS[:3]):
        require(sum(x[index] for x in samples) == row[key], "Movement timing mismatch")
    native = row["tick_ns"]
    laps = row["producer_tick_ns"]
    require(
        isinstance(native, list)
        and isinstance(laps, list)
        and len(native) == len(laps) == 95
        and all(integer(x) for x in native + laps),
        "Invalid tick counts",
    )
    require(
        native == [sum(x[0] for x in samples[i : i + 12]) for i in range(0, TOTAL, 12)]
        and all(a <= b for a, b in zip(native, laps, strict=True))
        and 0 < sum(laps) <= row["loop_ns"],
        "Inconsistent tick clocks",
    )
    foreground = sum(row[k] for k in COSTS[:4])
    if row["mode"].startswith("sync"):
        foreground += row["write_ns"]
    require(
        0 < foreground <= row["loop_ns"]
        and row["loop_ns"] + row["drain_ns"] + row["flush_ns"] <= row["total_ns"]
        and row["write_ns"] + row["flush_ns"] <= row["total_ns"],
        "Impossible elapsed time",
    )


def check_run(row, mode, workers, traffic):
    fault = mode == "failed"
    off = mode == "off"
    written = 0 if off else FAILED_AT if fault else TOTAL
    length = 0 if off else PREFIX_BYTES if fault else FULL_BYTES
    require(
        row["mode"] == mode
        and matches(
            row,
            workers=workers,
            steps=TOTAL,
            first=0,
            last=LAST,
            completed=26,
            written=written,
            written_bytes=length,
            generated_bytes=0 if off else FULL_BYTES,
        )
        and row["complete"] is (not fault and not off)
        and row["error"] == ("write" if fault else None),
        "Unexpected recording status",
    )
    if not off:
        require(row["generated_sha256"] == TURN_DIGEST, "Generated traffic changed")
    else:
        require(all(row[k] == 0 for k in COSTS[1:7]), "Unexpected recording work")
    samples = row["samples"]
    require(isinstance(samples, list) and len(samples) == TOTAL, "Missing samples")
    previous = accepted = 0
    stopped = False
    for i, x in enumerate(samples):
        require(
            isinstance(x, list)
            and len(x) == 9
            and all(integer(n) for n in x[:6] + x[7:])
            and type(x[6]) is bool,
            "Malformed step sample",
        )
        depth, charge, done, failed = x[3:7]
        require(
            traffic[i] == (x[7], x[8]) and previous <= done <= min(i + 1, written),
            "Traffic or writer count changed",
        )
        previous = done
        if mode in MODES:
            require(
                depth <= MAX_LINES
                and charge <= MAX_BYTES
                and bool(charge) == bool(depth)
                and charge >= depth,
                "Invalid queue charge",
            )
            if failed:
                require(
                    fault
                    and i > FAILED_AT
                    and done == FAILED_AT
                    and depth + done == accepted,
                    "Unexpected failure boundary",
                )
                stopped = True
            else:
                require(
                    not stopped and done + depth == i + 1 and depth > 0,
                    "Incomplete FIFO snapshot",
                )
                accepted = i + 1
        else:
            require(
                x[2:5] == [0, 0, 0] and not failed and done == (0 if off else i + 1),
                "Unexpected queue",
            )
            accepted = done
    require(
        matches(
            row,
            accepted=accepted,
            peak_lines=max(x[3] for x in samples),
            peak_bytes=max(x[4] for x in samples),
        )
        and (not fault or accepted > FAILED_AT),
        "Bad queue totals",
    )
    times(row, samples)


def load(root):
    with (root / "summary.json").open("rb") as f:
        raw = f.read(2**20 + 1)
    require(len(raw) <= 2**20, "Oversized report")
    try:
        report = json.loads(raw)
        workers = report["workers"]
        require(
            report["schema"] == "citiesspire.trace-study.v1"
            and report["passed"] is True
            and report["release"] is True
            and integer(workers)
            and workers in (1, 2)
            and matches(
                report,
                max_lines=MAX_LINES,
                max_bytes=MAX_BYTES,
                fail_at=FAILED_AT,
                delay_ms=8,
                stride=16,
            )
            and set(report["runs"]) == set(report["checks"]) == set(FILES),
            "Expected a complete release study",
        )
        source = read_bytes(root / "sync.jsonl", FULL_BYTES)
        require(
            hashlib.sha256(source).hexdigest() == TURN_DIGEST,
            "Reference recording changed",
        )
        counts = [
            json.loads(x)["state"]["sample"]["counts"] for x in source.splitlines()
        ]
        traffic = [(c["active"], c["completed"]) for c in counts]
        check_run(report["baseline"], "off", workers, traffic)
        for mode in FILES:
            check_run(report["runs"][mode], mode, workers, traffic)
            comparison = report["checks"][mode]
            evidence = comparison["file"]
            fault = mode == "failed"
            length = PREFIX_BYTES if fault else FULL_BYTES
            lines = FAILED_AT if fault else TOTAL
            require(
                comparison["traffic"] is True
                and evidence["passed"] is True
                and evidence["first"] is None
                and matches(evidence, matched=lines, total=lines, bytes=length),
                "Incomplete comparison",
            )
            require(
                read_bytes(root / f"{mode}.jsonl", length) == source[:length],
                f"{mode} recording changed",
            )
    except (KeyError, IndexError, TypeError, RecursionError) as e:
        raise ValueError("Malformed native trace evidence") from e
    return report


class Study:
    # The last display position reports writer shutdown, never a traffic step.
    end = TOTAL

    def __init__(self, directory):
        self.root = Path(directory)
        self.report = load(self.root)
        self.select("slow")

    def select(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown recording mode")
        self.mode = mode
        self.run = self.report["runs"][mode]
        self.sync = self.report["runs"]["sync_slow" if mode == "slow" else "sync"]
        self.samples = self.run["samples"]
        self.peak = max(range(TOTAL), key=lambda k: self.samples[k][4])
        self.holds = {
            "start": 0,
            "checkpoint": 418,
            "last_commit": LAST,
            "finish": self.end,
        }
        if mode == "failed":
            self.holds["first_missing"] = FAILED_AT
        elif self.peak > 0:
            self.holds["peak_memory"] = self.peak

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Invalid trace position")
        return self.samples[min(step, LAST)]

    def verify(self):
        require(load(self.root) == self.report, "Results changed since opening")
        fault = self.mode == "failed"
        return {
            "passed": not fault,
            "matched": FAILED_AT if fault else TOTAL,
            "total": TOTAL,
            "prefix_verified": fault,
        }
