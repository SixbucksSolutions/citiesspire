"""External verifier and display adapter for the native guided queue."""

import argparse
import json
import subprocess
import tempfile
from itertools import zip_longest
from pathlib import Path

import fixture_queue
from fixture_format import FIXTURES, read
from fixture_lab import REFERENCE, difference, load, manifest
from intake_study import WINDOW, build
from motion import STEPS
from run_trace import default_directory
from scaling_study import save_mismatch

QUEUE = FIXTURES / "queue.json"
FOCUS = 233


def native(exe, path=QUEUE, *, drain=False, motion=None):
    args = [exe, path, "--queue"]
    if drain:
        args.append("--drain")
    if motion is not None:
        args.extend(["--motion", motion])
    proc = subprocess.run(
        args, check=True, capture_output=True, timeout=60, creationflags=WINDOW
    )
    return proc.stdout.splitlines(keepends=True)


def reference(doc):
    return fixture_queue.run("queue", doc["seed"], doc["body"], drain=True)


def compare(expected, actual, *, directory=None):
    """Keep the first mismatched pair including short, extra and malformed rows."""
    matched = total = 0
    first = None
    for total, (left, right) in enumerate(
        zip_longest(expected, actual, fillvalue=b""), 1
    ):
        if left == right:
            matched += 1
        elif first is None:
            root = (
                directory
                if directory is not None
                else default_directory().parent / "native-queue-differences"
            )
            evidence = save_mismatch(left, right, total, root=root)
            try:
                detail = difference(total, left, right)
            except ValueError, TypeError, KeyError:
                detail = {"field": "invalid record"}
            # A one-based file position need not equal the scenario's tick.
            # Keep the fallback record number even for unreadable JSON.
            first = {"record": total, **evidence, **(detail or {"field": "record"})}
    return {
        "passed": total > 0 and first is None,
        "matched": matched,
        "total": total,
        "first": first,
    }


def focus_body(frame):
    return next((v for v in frame["vehicles"] if v["slot"] == FOCUS), None)


class Study:
    """Precompute both proofs. Only Rust motion samples supply the map."""

    def __init__(self, *, executable=None, directory=None):
        self.executable = build() if executable is None else executable
        self.directory = directory
        doc = load(QUEUE, "queue")
        self.seed = doc["seed"]
        self.inputs = doc["body"]["inputs"]
        self.vehicles = {r["slot"]: r for r in self.inputs["requests"]}
        self.horizon = self.inputs["ticks"]
        with tempfile.TemporaryDirectory() as folder:
            frames = Path(folder, "frames.jsonl")
            self.lines = native(self.executable, drain=True, motion=frames)
            self.frames = [
                json.loads(line) for line in frames.read_bytes().splitlines()
            ]
        self.result = compare(reference(doc), self.lines, directory=directory)
        self.pinned = manifest(self.lines[: self.horizon]) == read(REFERENCE)["queue"]
        self.result["passed"] &= self.pinned
        self.records = [json.loads(line) for line in self.lines]
        self.end = len(self.frames)
        if self.end != len(self.records) * STEPS:
            raise ValueError("Incomplete native movement stream")
        self.frames.insert(
            0,
            {
                "tick": 0,
                "substep": 0,
                "vehicles": [],
                "departed": [],
                "queued": 0,
                "offmap": 0,
                "freeway": False,
                "completed": 0,
            },
        )
        exited = set()
        requested = 0
        for index, frame in enumerate(self.frames):
            if index:
                tick, sub = divmod(index - 1, STEPS)
                if (frame["tick"], frame["substep"]) != (tick + 1, sub + 1):
                    raise ValueError("Unexpected motion sample order")
                if sub == 0:
                    requested += len(self.records[tick]["state"]["arrivals"])
            exited.update(frame["departed"])
            frame["requested"] = requested
            frame["focus_status"] = (
                "crossed exit gate"
                if FOCUS in exited
                else "not arrived"
                if frame["tick"] < self.vehicles[FOCUS]["created_tick"]
                else "off map"
            )
        if exited != set(self.vehicles):
            raise ValueError("Native queue has unaccounted requests after draining")
        active = [(i, v) for i, f in enumerate(self.frames) if (v := focus_body(f))]
        gate = active[-1][0]
        self.holds = {
            "approach": next(
                i for i, v in active if v["road"] == "i280" and v["front"] >= 200
            ),
            "queue": next(
                i for i, v in active if v["road"] == "surface" and v["speed"] == 0
            ),
            "gate": gate,
            "exit": next(
                i for i, f in enumerate(self.frames) if FOCUS in f["departed"]
            ),
            "horizon": self.horizon * STEPS,
            "final": self.end,
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside native queue")
        return self.frames[step]

    def payload(self, step):
        f = self.sample(step)
        car = focus_body(f)
        road = (
            car["road"]
            if car
            else {
                "crossed exit gate": "exited",
                "not arrived": "pending",
                "off map": "outside",
            }[f["focus_status"]]
        )
        return {
            "phase": next(
                (k for k, v in self.holds.items() if v == step),
                "start" if not step else "motion",
            ),
            "tick": f["tick"],
            "substep": f["substep"],
            "slot": FOCUS,
            "road": road,
            "front": car["front"] if car else -1,
            "vehicle_speed": car["speed"] if car else 0,
            "requested": f["requested"],
            "completed": f["completed"],
            "waiting": f["requested"] - f["completed"],
            "queued": f["queued"],
            "offmap": f["offmap"],
            "freeway": f["freeway"],
            **{k: self.result[k] for k in ("matched", "total", "passed")},
        }

    def verify(self, recorded):
        """Fresh native process against the window file and Python reference."""
        rows = native(self.executable, drain=True)
        proof = compare(reference(load(QUEUE, "queue")), rows, directory=self.directory)
        if not proof["passed"]:
            return proof
        with Path(recorded).open("rb") as file:
            result = compare(rows, file, directory=self.directory)
        result["passed"] &= manifest(rows[: self.horizon]) == read(REFERENCE)["queue"]
        return result

    def report(self):
        return {
            "steps": self.end,
            "holds": self.holds,
            "pinned_reference": self.pinned,
            "bytes": sum(map(len, self.lines)),
            "horizon": self.records[self.horizon - 1]["state"]["counters"],
            "final": self.records[-1]["state"]["counters"],
            **self.result,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", type=Path, help="Compare an existing full drain recording"
    )
    args = parser.parse_args()
    study = Study()
    result = study.report()
    if args.check is not None:
        result["replay"] = study.verify(args.check)
    print(json.dumps(result, indent=2, allow_nan=False))
    if (
        not result["passed"]
        or args.check is not None
        and not result["replay"]["passed"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
