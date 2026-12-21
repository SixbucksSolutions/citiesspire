"""Read the bounded Rust replay without loading its whole movement history."""

import hashlib
import json
from pathlib import Path

START = 3 * 3600
END = 10 * 3600
MINUTES = (END - START) // 60
STEPS = 12
TOTAL = (END - START) * STEPS
STAGES = (25, 50, 100)
COUNTS = ("requested", "active", "offmap", "waiting", "arrived", "exit_queue")
LIMIT = 256 * 1024


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def integer(x, low=0, high=2**63 - 1):
    return type(x) is int and low <= x <= high


def ledger(row):
    require(
        all(integer(row[k], 0, 231000) for k in (*COUNTS, "unfinished"))
        and row["unfinished"] == row["active"] + row["offmap"]
        and row["requested"] == row["arrived"] + row["unfinished"]
        and row["offmap"] + row["exit_queue"] <= row["waiting"] <= row["unfinished"],
        "Unbalanced peak ledger",
    )


def validate_frame(frame, prior):
    require(
        frame["second"] == prior["second"] + 60 and integer(frame["second"]),
        "Invalid minute",
    )
    for model in ("micro", "fifo"):
        require(len(frame[model]) == 2, "Expected both directions")
        for d, c in enumerate(frame[model]):
            ledger(c)
            require(
                c["requested"] == frame["micro"][d]["requested"]
                and all(c[k] >= prior[model][d][k] for k in ("requested", "arrived")),
                "Inconsistent traffic",
            )
    seen = set()
    previous = {}
    stopped = 0
    for slot, lane, remaining, speed, truck in frame["exit"]:
        require(
            integer(slot, 0, 116999)
            and slot not in seen
            and integer(lane, 1, 5)
            and slot % 5 + 1 == lane
            and type(truck) is bool
            and integer(speed, 0, 1429)
            and integer(remaining, -11999 if truck else -4499, 300000),
            "Invalid exit pose",
        )
        require(remaining >= previous.get(lane, -12000), "Overlapping vehicles")
        previous[lane] = remaining + (12000 if truck else 4500) + 2000
        seen.add(slot)
        stopped += speed == 0
    require(
        stopped <= frame["micro"][0]["exit_queue"]
        and len(seen) <= frame["micro"][0]["active"],
        "Invalid exit queue",
    )


def timing(row, *, parallel=False, start=START, end=END):
    require(
        all(
            integer(row[k], 0)
            for k in (
                "ticks",
                "wall_ns",
                "west_ns",
                "east_ns",
                "coord_ns",
                "p95_ns",
                "worst_ns",
                "worst_second",
                "over_250_ms",
            )
        )
        and row["ticks"] == end - start
        and start <= row["worst_second"] < end
        and 0 < row["p95_ns"] <= row["worst_ns"] <= row["wall_ns"]
        and row["over_250_ms"] <= row["ticks"]
        and (row["worst_ns"] > 250000000) == (row["over_250_ms"] > 0),
        "Inconsistent timing",
    )
    cost = {
        "West movement": row["west_ns"],
        "East movement": row["east_ns"],
        "Coordination": row["coord_ns"],
    }
    require(row["slowest"] == max(cost, key=lambda k: cost[k]), "Inconsistent stage")
    require(
        (
            max(row["west_ns"], row["east_ns"]) + row["coord_ns"]
            <= row["wall_ns"]
            <= sum(cost.values())
            if parallel
            else row["wall_ns"] == sum(cost.values())
        ),
        "Inconsistent wall time",
    )
    return {
        **{
            k + "_ms": row[k + "_ns"] / 1e6
            for k in ("wall", "west", "east", "p95", "worst")
        },
        "slowest": row["slowest"],
    }


def zero():
    return {
        "second": START,
        "micro": [dict.fromkeys((*COUNTS, "unfinished"), 0) for _ in range(2)],
        "fifo": [dict.fromkeys((*COUNTS, "unfinished"), 0) for _ in range(2)],
        "exit": [],
    }


def load_stage(root, stage, percent):
    receipt = stage["receipt"]
    require(
        integer(stage["percent"])
        and stage["percent"] == percent
        and integer(receipt["matched"])
        and receipt["matched"] == TOTAL
        and integer(receipt["bytes"], 1, 512 * 1024 * 1024)
        and integer(receipt["pose_checks"], 1)
        and integer(receipt["peak_active"], 1, 231000)
        and integer(receipt["peak_lines"], 1, 4096)
        and integer(receipt["peak_bytes"], 1, 16 * 1024 * 1024),
        "Incomplete worker replay",
    )
    metrics = {
        k: timing(stage["metrics"][k], parallel=k == "two") for k in ("one", "two")
    }
    frames = [zero()]
    path = root / f"peak-{percent}.jsonl"
    require(path.stat().st_size == receipt["bytes"], "Recording size changed")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for step in range(TOTAL):
            line = stream.readline(LIMIT + 1)
            require(
                len(line) <= LIMIT and line.endswith(b"\n"), "Invalid movement record"
            )
            digest.update(line)
            if step == 0:
                setup = json.loads(line)["setup"]
                require(
                    (
                        setup["model"],
                        setup["percent"],
                        setup["start"],
                        setup["cutoff"],
                        setup["steps_per_tick"],
                        setup["duration"],
                    )
                    == ("fixed-path-v1", percent, START, END, STEPS, TOTAL - 1),
                    "Different peak inputs",
                )
            if (step + 1) % (60 * STEPS):
                continue
            row = json.loads(line)
            require(
                row["schema"] == "citiesspire.turn.v2"
                and row["tick"] == step
                and row["substep"] == 11
                and row["seed"] == 42
                and row["scenario"] == "morning_peak",
                "Bad sample clock",
            )
            sample = row["state"]["sample"]
            frame = sample["minute"]
            validate_frame(frame, frames[-1])
            require(
                sample["second"] + 1 == frame["second"]
                and [[c[k] for k in COUNTS] for c in frame["micro"]]
                == sample["counts"],
                "Sample differs from its turn",
            )
            frames.append(frame)
        require(
            not stream.read(1) and digest.hexdigest() == receipt["sha256"],
            "Movement replay mismatch",
        )
    require(
        all(frames[-1][k] == stage[k] for k in ("micro", "fifo")),
        "Different cutoff totals",
    )
    require(
        max(sum(d["active"] for d in f["micro"]) for f in frames)
        <= receipt["peak_active"]
        and max(f["micro"][0]["exit_queue"] for f in frames)
        <= receipt["peak_west_exit"],
        "Invalid reported maximum",
    )
    return frames, metrics


def load(root):
    with (root / "summary.json").open("rb") as stream:
        raw = stream.read(65537)
    require(len(raw) <= 65536, "Oversized peak summary")
    try:
        report = json.loads(raw)
        require(
            report["schema"] == "citiesspire.morning-peak.v1"
            and report["passed"] is True
            and report["release"] is True
            and (
                report["start"],
                report["cutoff"],
                report["seed"],
                report["steps_per_tick"],
            )
            == (START, END, 42, STEPS),
            "Successful native release results required",
        )
        data = {
            n: load_stage(root, r, n)
            for n, r in zip(STAGES, report["stages"], strict=True)
        }
        return report, data
    except (KeyError, TypeError, IndexError, RecursionError) as exc:
        raise ValueError("Invalid peak study") from exc


class Study:
    end = MINUTES

    def __init__(self, directory):
        self.root = Path(directory)
        self.report, self.data = load(self.root)
        self.select(100)

    def select(self, percent):
        if percent not in STAGES:
            raise ValueError("Invalid demand stage")
        self.percent = percent
        self.frames, self.metrics = self.data[percent]
        self.holds = {
            "Lead-in": 0,
            "Rush starts": 60,
            "05:00": 120,
            "Peak queue": max(
                range(1, len(self.frames)),
                key=lambda i: self.frames[i]["micro"][0]["exit_queue"],
            ),
            "Cutoff": self.end,
        }

    def sample(self, step):
        if not integer(step, 0, self.end):
            raise ValueError("Invalid minute")
        return self.frames[step]

    def verify(self):
        # Re-open all three immutable files. A valid report from a different
        # run cannot clear a mismatch for this window.
        require(
            load(self.root) == (self.report, self.data),
            "Evidence changed since opening",
        )
        return {"passed": True, "matched": TOTAL, "total": TOTAL}
