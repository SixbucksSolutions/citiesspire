"""Replay an isolated car along every bounded bridge path, including the island."""

import argparse
import json
from copy import deepcopy
from itertools import groupby
from pathlib import Path

from choice_flow import STEPS
from coverage_audit import fault_copy, inspect, observations
from coverage_network import Corridor
from coverage_probes import drive
from native_queue_study import compare
from run_trace import default_directory
from shore_graph import ESSEX, FREMONT
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream

PRESETS = {
    "sf": (ESSEX, None),
    "oakland": (None, FREMONT),
    "east_exit": (None, "east.ybi.exit"),
    "west_exit": (None, "west.ybi.exit"),
    "east_entry": ("east.ybi.entry", "east.branch.1"),
    "west_entry": ("west.ybi.entry", None),
}


class Run:
    """Each probe gets its own empty road. Only the observation clock is shared."""

    event = "coverage_frame"

    def __init__(self, seed=42, *, workers=1):
        self.seed = seed
        self.corridor = c = Corridor(seed)
        self.report = inspect(c, c.graph)
        if not self.report["passed"]:
            raise ValueError(f"Corridor inventory mismatch: {self.report}")
        self.probes = drive(c, c.paths, seed, workers=workers)
        self.crossings = observations(c, self.probes)
        if any(self.crossings[k] for k in ("unobserved", "unexpected", "mismatches")):
            raise ValueError(f"Physical crossing mismatch: {self.crossings}")
        self.end = max(p.end for p in self.probes)

    def setup(self):
        return {
            "scenario": "bridge_coverage",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "inputs": {
                "model": "coverage-v001",
                "traffic": "isolated passenger probes",
                "lane_changes": False,
                "rear_exit": True,
            },
            "layout": self.corridor.layout(),
            "demand": [deepcopy(p.request) for p in self.probes],
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Expected a recorded step")
        row = {
            "step": step,
            "substep": step % STEPS,
            "vehicles": [deepcopy(p.rows[step]) for p in self.probes if step < p.end],
            "events": [event for p in self.probes for event in p.events(step)],
            "completed": sum(p.end <= step for p in self.probes),
        }
        if step == self.end:
            row["outcomes"] = [deepcopy(p.outcome) for p in self.probes]
            row["coverage"] = deepcopy(self.crossings)
        return row

    def turns(self):
        host = {
            "schema": SCHEMA,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "seed": self.seed,
            "demo": True,
        }
        stream = TurnStream()
        stream.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            turn = stream.consume(
                dict(host, event=self.event, tick=step, sample=self.sample(step))
            )
            yield json_bytes(turn) + b"\n"


def checkpoints(probe, end):
    """Pin pauses to observed bumper crossings, even on short island journeys."""
    entries = [
        (i, e["target"])
        for i in range(probe.end)
        for e in probe.events(i)
        if e["event"] == "enter"
    ]
    release = next(
        i for i in range(probe.end) for e in probe.events(i) if e["event"] == "release"
    )
    holds = {"join": entries[0][0], "clear": release}
    for i, key in entries[1:-1]:
        if key.endswith(".part.2"):
            holds["island"] = i
    if len(entries) > 1:
        holds["exit"] = entries[-1][0]
    if probe.end < end:
        holds["arrived"] = probe.end
    holds["final"] = end
    return holds


class Study(Run):
    """Read-only display choices never enter setup or committed observations."""

    def __init__(self, seed=42, *, directory=None):
        super().__init__(seed, workers=2)
        self.directory = (
            directory or default_directory().parent / "coverage-differences"
        )
        baseline = Run(seed)
        self.result = compare(baseline.turns(), self.turns(), directory=self.directory)
        self.control = inspect(self.corridor, fault_copy(self.corridor))
        self.reference_paths = [
            tuple(k for k, _ in groupby(r["key"] for r in p.rows))
            for p in baseline.probes
        ]
        self.presets = {
            key: next(
                i
                for i, p in enumerate(self.corridor.paths)
                if (a is None or a == p[0]) and (b is None or b == p[-1])
            )
            for key, (a, b) in PRESETS.items()
        }
        self.fault = False
        self.select(self.presets["sf"])

    def select(self, index):
        if type(index) is not int or not 0 <= index < len(self.probes):
            raise ValueError("Unknown probe")
        self.index = index
        self.focus = self.probes[index]
        self.path = self.corridor.paths[index]
        self.holds = checkpoints(self.focus, self.end)
        self.visits = [(0, self.path[0])] + [
            (i, e["target"])
            for i in range(self.focus.end)
            for e in self.focus.events(i)
            if e["event"] == "enter"
        ]

    @property
    def audit(self):
        return self.control if self.fault else self.report

    def payload(self, step):
        car = self.focus.rows[step] if step < self.focus.end else None
        audit = self.audit
        return {
            "index": self.index,
            "direction": self.focus.sections[0].direction,
            "phase": next(
                (k for k, i in self.holds.items() if i == step),
                "motion" if step else "start",
            ),
            "held": len(car["held"]) if car else 0,
            "arrived": not car,
            "visited": sum(t <= step for t, _ in self.visits),
            "sections": len(self.path),
            "completed": sum(p.end <= step for p in self.probes),
            "fault": self.fault,
            "allowed": audit["routes"],
            "blocked": audit["rejected"],
            **{
                k: len(audit[k]) for k in ("missing", "extra", "illegal", "unreachable")
            },
            **{k: self.result[k] for k in ("passed", "matched", "total")},
        }

    def verify(self, path):
        with Path(path).open("rb") as recording:
            return compare(Run(self.seed).turns(), recording, directory=self.directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--turns", type=Path)
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--test-gaps", action="store_true")
    args = parser.parse_args()
    study = Study(args.seed)
    result = {
        **study.result,
        "paths": len(study.probes),
        "gateway_pairs": study.report["pairs"],
        "denied": study.report["rejected"],
        "grade_checks": study.report["grade_checks"],
        "observed": {k: v for k, v in study.crossings.items() if k != "movements"},
        "inaccessible": study.report["unreachable"],
        "unconnected_destinations": study.report["disconnected"],
        "undocumented": study.report["extra"],
        "missing": study.report["missing"],
        "illegal": study.report["illegal"],
        "scope": "Isolated probes, fixed lanes, estimated attachments. No calibration.",
    }
    if args.detail:
        result.update(
            audit=study.report,
            movements=study.crossings["movements"],
            trips=[p.outcome for p in study.probes],
            layout=study.corridor.layout(),
        )
    if args.test_gaps:
        test = {k: v for k, v in study.control.items() if k != "denied_pairs"}
        result["test_copy"] = test
        result["passed"] &= not test["passed"] and all(
            len(test[k]) == 1 for k in ("missing", "extra", "illegal", "unreachable")
        )
    if args.turns:
        with args.turns.open("xb") as file:
            file.writelines(study.turns())
    if args.check:
        result["recording"] = study.verify(args.check)
        result["passed"] &= result["recording"]["passed"]
    print(json.dumps(result, allow_nan=False, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
