"""Compare standalone Rust and Python merge records, including the dual-lane handoff."""

import argparse
import json
import subprocess
from pathlib import Path

from choice_flow import BRAKE, GAP
from fixture_format import FIXTURES, read
from fixture_lab import REFERENCE, load, manifest, run
from intake_study import WINDOW, build
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import json_bytes

MERGE = FIXTURES / "merge.json"


def native(exe, path=MERGE):
    process = subprocess.run(
        [exe, path, "--merge"],
        capture_output=True,
        check=True,
        timeout=60,
        creationflags=WINDOW,
    )
    return process.stdout.splitlines(keepends=True)


def body(sample, slot):
    return next((v for v in sample["vehicles"] if v["slot"] == slot), None)


def opening(previous):
    """Inspect the lane-2 gap at the start of this step, using public coordinates.

    The sign is longitudinal. Adjacent vehicles can overlap along the road
    before they share a lane. The engine makes its decision at full precision.
    """
    car = body(previous, 0)
    truck = body(previous, 1)
    if not car or not truck:
        return {}
    front, rear = (car, truck) if car["x"] > truck["x"] else (truck, car)
    gap = front["x"] - front["length"] - rear["x"]
    result = {"gap": round(gap, 7)}
    if car["lane"] == 3 and car["target"] is None:
        speed = rear["speed"]
        result["needed"] = round(GAP + speed**2 / (2 * BRAKE) + speed, 7)
    return result


def observations(records):
    """Read each run independently. Never infer a reservation from the drawing."""
    previous = {"vehicles": []}
    exits = {}
    result = []
    for record in records:
        sample = record["state"]["sample"]
        for event in sample["events"]:
            if event["event"] == "complete":
                exits[event["slot"]] = sample["step"]
        owners = [v["slot"] for v in sample["vehicles"] if len(v["lanes"]) == 2]
        if len(owners) > 1:
            raise ValueError("Unexpected second reservation in the one-ramp case")
        car = body(sample, 0)
        result.append(
            {
                **opening(previous),
                "owner": owners[0] if owners else -1,
                "lanes": car["lanes"] if car else [],
                "brakes": sample["counts"]["brake_events"],
                "completed": sample["counts"]["completed"],
                "requested": sample["counts"]["requested"],
                "car_exit": exits.get(0, -1),
                "truck_exit": exits.get(1, -1),
            }
        )
        previous = sample
    return result


def event_step(records, event, slot):
    return next(
        row["tick"]
        for row in records
        if any(
            e["event"] == event and e["slot"] == slot
            for e in row["state"]["sample"]["events"]
        )
    )


class Study:
    """Run both engines independently. Only the external verifier sees expected bytes."""

    def __init__(self, *, executable=None, directory=None):
        self.exe = build() if executable is None else executable
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "native-merge-differences"
        )
        doc = load(MERGE, "merge")
        self.seed = doc["seed"]
        self.lines = native(self.exe)
        reference = list(run(doc))
        self.result = compare(reference, self.lines, directory=self.directory)
        self.fingerprint = manifest(self.lines)
        self.pinned = self.fingerprint == read(REFERENCE)["merge"]
        self.result["passed"] &= self.pinned
        self.records = [json.loads(line) for line in self.lines]
        self.python = [json.loads(line) for line in reference]
        self.rust_values = observations(self.records)
        self.python_values = observations(self.python)
        self.end = len(self.records) - 1
        self.holds = {
            "yield": event_step(self.python, "yield", 0),
            "reserve": event_step(self.python, "start", 0),
            "release": event_step(self.python, "finish", 0),
            "car": event_step(self.python, "complete", 0),
            "truck": event_step(self.python, "complete", 1),
            "final": self.end,
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside native merge")
        return self.records[step]["state"]["sample"]

    def payload(self, step):
        phase = next(
            (k for k, s in self.holds.items() if s == step),
            "start" if step == 0 else "motion",
        )
        return {
            "phase": phase,
            **self.rust_values[step],
            **{k: self.result[k] for k in ("passed", "total", "matched")},
        }

    def verify(self, recorded):
        rows = native(self.exe)
        ref = compare(run(load(MERGE, "merge")), rows, directory=self.directory)
        if not ref["passed"]:
            return ref
        with Path(recorded).open("rb") as file:
            verdict = compare(rows, file, directory=self.directory)
        verdict["passed"] &= manifest(rows) == read(REFERENCE)["merge"]
        return verdict

    def report(self):
        return {
            **self.result,
            "pinned": self.pinned,
            "manifest": self.fingerprint,
            "holds": self.holds,
            "summary": self.sample(self.end)["summary"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", type=Path, help="Compare a recorded merge JSONL with both engines"
    )
    parser.add_argument(
        "--inject",
        action="store_true",
        help="Alter one reservation in a private copy to test detection",
    )
    args = parser.parse_args()
    study = Study()
    report = study.report()
    passed = report["passed"]
    if args.check:
        report["replay"] = study.verify(args.check)
        passed &= report["replay"]["passed"]
    if args.inject:
        step = study.holds["reserve"]
        rows = study.lines.copy()
        changed = json.loads(rows[step])
        changed["state"]["sample"]["vehicles"][0]["lanes"] = [3]
        rows[step] = json_bytes(changed) + b"\n"
        fault = compare(study.lines, rows, directory=study.directory)
        report["fault_copy"] = fault["first"]
        passed &= (
            not fault["passed"]
            and fault["first"] is not None
            and fault["first"]["record"] == step + 1
        )
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
