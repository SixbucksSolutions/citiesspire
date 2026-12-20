"""Check the same ten-lane bridge through one reference and two isolated workers."""

import argparse
import json
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path

import native_leader
from choice_flow import ACCEL, BRAKE, CHANGE, GAP, STEPS, LeaderLookup, PythonLookup
from loop_study import compare
from native_queue_study import compare as compare_bytes
from run_trace import default_directory
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream
from twoway_flow import (
    CHANGE_AT,
    DIRECTIONS,
    LENGTH,
    RELEASE,
    TRUCKS,
    WEST_GATE,
    WORLD,
    Traffic,
)


def truck(frame, direction):
    return next((v for v in frame["vehicles"] if v["slot"] == TRUCKS[direction]), None)


def ledger(traffic):
    """One outcome per issued request, with the committed assignment and milestones."""
    trips = {}
    for req in traffic.requests:
        slot = req["slot"]
        direction = req["direction"]
        out = traffic.trials[direction].outcomes[slot]
        if slot in trips or req["id"] != out["id"]:
            raise ValueError("Trip identity changed")
        row = {**out, "direction": direction, "kind": req["kind"], "entered": {}}
        row["brake_events"] = row.pop("braking")
        trips[slot] = row
    for frame in traffic.frames:
        for v in frame["vehicles"]:
            record = trips[v["slot"]]
            if v["id"] != record["id"] or v["direction"] != record["direction"]:
                raise ValueError("Carriageway assignment changed")
            record["entered"].setdefault(v["segment"], frame["step"])
        for event in frame["events"]:
            if event["event"] == "complete":
                record = trips[event["slot"]]
                if record["direction"] != event["direction"] or "exit_step" in record:
                    raise ValueError("Invalid exit")
                record["exit_step"] = frame["step"]
    for row in trips.values():
        if (
            list(row["entered"]) != ["approach", "deck", "receiving"]
            or "exit_step" not in row
        ):
            raise ValueError("Incomplete crossing")
    return trips


class Run:
    def __init__(
        self,
        seed=42,
        *,
        factory: Callable[[], LeaderLookup] = PythonLookup,
        workers=1,
        release=RELEASE,
    ):
        self.seed = seed
        self.traffic = Traffic(seed, factory, workers=workers, release=release)
        self.queries = self.traffic.queries
        self.end = self.traffic.end
        self.trips = ledger(self.traffic)
        self.traffic.frames[-1]["outcomes"] = [
            self.trips[k] for k in sorted(self.trips)
        ]

    def setup(self):
        return {
            "scenario": "two_way_bridge",
            "steps_per_tick": STEPS,
            "duration": self.end,
            "demand": deepcopy(self.traffic.requests),
            "layout": deepcopy(self.traffic.corridor.layout()),
            "inputs": {
                "model": WORLD,
                "west_stop": WEST_GATE,
                "open_step": self.traffic.release,
                "steer_from": CHANGE_AT,
                "acceleration": ACCEL,
                "brake_limit": BRAKE,
                "change": CHANGE,
                "gap": GAP,
                "rear_exit": True,
                "units": "schematic distance per movement step",
                "order": "east then west, front first then slot within each phase",
            },
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Invalid bridge step")
        return deepcopy(self.traffic.frames[step])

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
        for step, frame in enumerate(self.traffic.frames):
            row = stream.consume(
                dict(host, event="twoway_frame", tick=step, sample=frame)
            )
            if row is None:
                raise ValueError("Missing bridge frame")
            yield json_bytes(row) + b"\n"


def stops(run):
    west = run.trips[TRUCKS["west"]]
    frames = run.traffic.frames
    return {
        "deck": west["entered"]["deck"],
        "claim": next(
            f["step"]
            for f in frames
            if any(
                e["slot"] == TRUCKS["west"] and e["event"] == "start"
                for e in f["events"]
            )
        ),
        "crossing": next(
            f["step"]
            for f in frames
            if (v := truck(f, "west")) and v["station"] <= LENGTH / 2
        ),
        "receiving": west["entered"]["receiving"],
        "queue": next(
            f["step"]
            for f in frames
            if (v := truck(f, "west"))
            and v["stopped"]
            and f["counts"]["west"]["queued"] == f["counts"]["west"]["unfinished"]
        ),
        "release": run.traffic.release,
        "final": run.end,
    }


def parallel_run(seed):
    return Run(seed, factory=native_leader.build().lookup, workers=2)


class Study:
    def __init__(self, seed=42, *, directory=None):
        self.seed = seed
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "twoway-differences"
        )
        self.view = parallel_run(seed)
        self.end = self.view.end
        self.holds = stops(self.view)
        self.result = self._compare(Run(seed), self.view)

    def _compare(self, reference, view):
        result = compare(reference, view, self.directory)
        result["first"] = result["first_difference"]
        return result

    def setup(self):
        return self.view.setup()

    def sample(self, step):
        return self.view.sample(step)

    def payload(self, step, direction):
        if direction not in DIRECTIONS:
            raise ValueError("Unknown truck direction")
        frame = self.sample(step)
        car = truck(frame, direction)
        slot = TRUCKS[direction]
        trip = self.view.trips[slot]
        counts = frame["counts"]
        phase = next(
            (name for name, x in self.holds.items() if x == step),
            "start" if step == 0 else "motion",
        )
        return {
            "phase": phase,
            "direction": direction,
            "slot": slot,
            "id": trip["id"],
            "segment": car["segment"]
            if car
            else "completed"
            if step >= trip["exit_step"]
            else "pending",
            "lane": car["lane"] if car else 0,
            "held": sum(1 << n for n in car["lanes"]) if car else 0,
            **{
                f"{d}_{k}": counts[d][k]
                for d in DIRECTIONS
                for k in ("queued", "completed")
            },
            **{
                k: sum(c[k] for c in counts.values())
                for k in ("requested", "completed", "unfinished")
            },
            **{k: self.result[k] for k in ("passed", "matched", "total")},
        }

    def verify(self, path):
        reference = Run(self.seed)
        result = self._compare(reference, parallel_run(self.seed))
        if not result["passed"]:
            return result
        with Path(path).open("rb") as f:
            checked = compare_bytes(reference.turns(), f, directory=self.directory)
        # The byte comparator uses a one-based record index as a fallback
        # tick. Only a decoded turn knows its zero-based simulation step.
        first = checked["first"]
        if first and first.get("field") == "invalid record":
            first.pop("tick", None)
        return checked

    def report(self):
        return {
            **self.result,
            "holds": self.holds,
            "counts": self.sample(self.end)["counts"],
            "trucks": [self.view.trips[slot] for slot in TRUCKS.values()],
            "attachments": self.setup()["layout"]["attachments"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=Path, help="Create a one-worker reference file")
    parser.add_argument(
        "--check", type=Path, help="Check an existing committed recording"
    )
    parser.add_argument(
        "--inject",
        action="store_true",
        help="Reverse one truck assignment in a private copy",
    )
    args = parser.parse_args()
    study = Study(args.seed)
    report = study.report()
    passed = report["passed"]
    if args.turns:
        with args.turns.open("xb") as f:
            f.writelines(Run(args.seed).turns())
    if args.check:
        report["recording"] = study.verify(args.check)
        passed &= report["recording"]["passed"]
    if args.inject:
        rows = list(study.view.turns())
        step = study.holds["crossing"]
        copy = json.loads(rows[step])
        probe = truck(copy["state"]["sample"], "west")
        if probe is None:
            raise ValueError("Missing west truck")
        probe["direction"] = "east"
        rows[step] = json_bytes(copy) + b"\n"
        fault = compare_bytes(study.view.turns(), rows, directory=study.directory)
        report["fault_copy"] = fault["first"]
        passed &= not fault["passed"] and fault["first"]["tick"] == step
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
