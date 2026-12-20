"""Probe directed shore connections on a shared clock and compare saved turns."""

import argparse
import json
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import accumulate, pairwise
from math import dist
from pathlib import Path
from types import ModuleType

from choice_flow import ACCEL, BRAKE, STEPS, Trial
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import creation, json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


class Polyline:
    """Distance along a directed sequence of connected strips."""

    points: tuple

    def measure(self):
        self.offsets = list(
            accumulate((dist(a, b) for a, b in pairwise(self.points)), initial=0.0)
        )

    def point(self, x):
        """Interpolate by road distance. Bodies may straddle either outer boundary."""
        i = max(0, min(len(self.points) - 2, bisect_right(self.offsets, x) - 1))
        t = (x - self.offsets[i]) / (self.offsets[i + 1] - self.offsets[i])
        return [
            round(a + t * (b - a), 7)
            for a, b in zip(self.points[i], self.points[i + 1], strict=True)
        ]


class Probe(Polyline):
    """A passenger car on an isolated directed path with no lateral choices."""

    def __init__(self, shore, index, seed=42):
        connection = shore.connections[index]
        pair = connection["source"], connection["target"]
        self.left, self.right = shore.route(pair)
        self.points = self.left.points + self.right.points[1:]
        self.measure()
        self.seam = self.offsets[len(self.left.points) - 1]
        self.length = self.offsets[-1]
        self.request = {
            **creation(
                seed, "vehicle", connection["id"], created_tick=0, world=shore.world
            ),
            "direction": connection["direction"],
            "path": list(pair),
            "movement": connection["id"],
            "slot": index,
            "kind": "car",
            "route": "through",
            "arrival": 0,
            "lane": int(
                (self.left if self.left.role == "deck" else self.right).key[-1]
            ),
        }
        trial = Trial(
            seed,
            requests=[self.request],
            length=self.length,
            rear_exit=True,
            merge_ramp=False,
            decision=lambda body, _others, _step: (body.lane, "required", False),
        )
        self.end = trial.end
        if trial.outcomes[index]["status"] != "completed":
            raise ValueError("Probe failed to clear destination")
        self.rows = [self.locate(f["vehicles"][0]) for f in trial.frames[:-1]]
        self.enter = next(i for i, v in enumerate(self.rows) if len(v["held"]) == 2)
        self.clear = next(
            i for i, v in enumerate(self.rows) if v["held"] == [self.right.id]
        )
        self.outcome = {
            "id": self.request["id"],
            "slot": index,
            "movement": connection["id"],
            "enter_step": self.enter,
            "release_step": self.clear,
            "exit_step": self.end,
            "travel": trial.outcomes[index]["travel"],
            "status": "completed",
        }

    def locate(self, v):
        x = v["x"]
        rear = x - v["length"]
        current = self.left if x < self.seam else self.right
        held = [self.left.id] if rear < self.seam else []
        if x >= self.seam:
            held.append(self.right.id)
        return {
            "id": v["id"],
            "slot": v["slot"],
            "speed": v["speed"],
            "distance": x,
            "front": self.point(x),
            "rear": self.point(rear),
            "held": held,
            "direction": current.direction,
            "segment": current.role,
            "key": current.key,
            "lane_id": current.id,
        }

    def events(self, step):
        for name, at in (
            ("depart", 0),
            ("enter", self.enter),
            ("release", self.clear),
            ("complete", self.end),
        ):
            if step == at:
                yield {
                    "slot": self.request["slot"],
                    "id": self.request["id"],
                    "movement": self.request["movement"],
                    "event": name,
                }


class ShoreRun:
    network: ModuleType

    def __init__(self, seed=42, *, workers=1):
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("Expected one or two workers")
        self.seed = seed
        self.shore = self.network.Shore(seed)
        indices = self.network.PROBES
        if workers == 2:
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = [
                    pool.submit(Probe, self.shore, i, seed) for i in reversed(indices)
                ]
                self.probes = [job.result() for job in reversed(jobs)]
        else:
            self.probes = [Probe(self.shore, i, seed) for i in indices]
        self.end = max(p.end for p in self.probes)
        inbound, outbound = sorted(self.probes, key=lambda p: p.left.role != "ramp")
        self.holds = {
            "entry": inbound.enter,
            "deck": inbound.clear,
            "exit": outbound.enter,
            self.network.CLEAR_STOP: outbound.clear,
            "final": self.end,
        }

    def setup(self):
        return {
            "scenario": f"{self.shore.side}_connections",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "inputs": {
                "model": self.shore.world,
                "units": "schematic distance per movement step",
                "acceleration": ACCEL,
                "brake_limit": BRAKE,
                "rear_exit": True,
                "order": "east then west",
                "policy": "isolated passenger probes",
            },
            "layout": self.shore.layout(),
            "demand": [deepcopy(p.request) for p in self.probes],
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside recording")
        result = {
            "step": step,
            "substep": step % STEPS,
            "vehicles": [deepcopy(p.rows[step]) for p in self.probes if step < p.end],
            "events": [e for p in self.probes for e in p.events(step)],
            "completed": sum(step >= p.end for p in self.probes),
        }
        if step == self.end:
            result["outcomes"] = [deepcopy(p.outcome) for p in self.probes]
        return result

    def turns(self):
        stream = TurnStream()
        host = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
        }
        stream.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            turn = stream.consume(
                dict(
                    host,
                    event=f"{self.shore.side}_frame",
                    tick=step,
                    sample=self.sample(step),
                )
            )
            if turn is None:
                raise ValueError("Missing shore record")
            yield json_bytes(turn) + b"\n"


class ShoreStudy(ShoreRun):
    run_type: type[ShoreRun]

    def __init__(self, seed=42, *, directory=None):
        super().__init__(seed, workers=2)
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / f"{self.shore.side}-differences"
        )
        self.connections = self.shore.connections
        self.result = compare(
            self.run_type(seed).turns(), self.turns(), directory=self.directory
        )

    def coverage(self, fault=False):
        if type(fault) is not bool:
            raise ValueError("Expected a boolean test selection")
        graph = (
            self.network.damaged_copy(self.shore.graph) if fault else self.shore.graph
        )
        return self.shore.audit(graph)

    def payload(self, step, index, fault):
        frame = self.sample(step)
        fields = {}
        for p in self.probes:
            direction = p.request["direction"]
            v = p.rows[step] if step < p.end else None
            fields[direction] = v["segment"] if v else "completed"
            fields[direction + "_held"] = len(v["held"]) if v else 0
        phase = next(
            (key for key, at in self.holds.items() if at == step),
            "start" if step == 0 else "motion",
        )
        return {
            "phase": phase,
            "index": index,
            "fault": fault,
            "completed": frame["completed"],
            **fields,
            **{k: len(v) for k, v in self.coverage(fault).items()},
            **{k: self.result[k] for k in ("passed", "matched", "total")},
        }

    def verify(self, path):
        with Path(path).open("rb") as file:
            result = compare(
                self.run_type(self.seed).turns(), file, directory=self.directory
            )
        first = result["first"]
        if first and first.get("field") == "invalid record":
            first.pop("tick", None)
        return result


def report_cli(study_type: type[ShoreStudy], description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--test-gaps", action="store_true")
    parser.add_argument("--layout", action="store_true")
    args = parser.parse_args()
    study = study_type(args.seed)
    report = {
        **study.result,
        "holds": study.holds,
        "coverage": study.coverage(),
        "outcomes": study.sample(study.end)["outcomes"],
    }
    passed = report["passed"]
    if args.layout:
        report["layout"] = study.setup()["layout"]
    if args.test_gaps:
        copy = study.coverage(True)
        report["test_copy"] = copy
        passed &= all(len(copy[k]) == 1 for k in ("missing", "extra", "illegal"))
    if args.turns:
        with args.turns.open("xb") as file:
            file.writelines(study.run_type(args.seed).turns())
    if args.check:
        report["recording"] = study.verify(args.check)
        passed &= report["recording"]["passed"]
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)
