"""Verify a native two-way trial against three previously accepted references."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from intake_study import WINDOW, build
from native_corridor_reference import EVENT, SEED, reference
from native_queue_study import compare
from run_trace import default_directory

MODES = ("held", "open")


def native(exe, mode, workers):
    run = subprocess.run(
        [exe, "--corridor", mode, str(workers)],
        capture_output=True,
        creationflags=WINDOW,
        timeout=45,
        check=True,
    )
    return run.stdout.splitlines(keepends=True)


def checked(exe, mode, directory):
    single = native(exe, mode, 1)
    paired = native(exe, mode, 2)
    for label, baseline in (("one worker", single), ("Python", reference(mode))):
        result = compare(baseline, paired, directory=directory)
        if not result["passed"]:
            raise ValueError(f"{mode} differs from {label} at {result['first']}")
    return paired


def vehicle(sample, slot):
    return next((v for v in sample["vehicles"] if v["slot"] == slot), None)


def finished(sample, slot):
    return next(t for t in sample["outcomes"] if t["slot"] == slot)


def stops(runs, mode):
    held = runs["held"]

    def at(test):
        return next(f["step"] for f in held if test(f))

    def midway(f):
        car = vehicle(f, 0)
        return car is not None and car["target"] == 2 and car["y"] <= 36

    result = {
        "Start": 0,
        "Merge": at(midway),
        "Island": at(
            lambda f: (vehicle(f, 0) or {}).get("section") == "east.deck.D3.part.2"
        ),
        "Weave": at(lambda f: len((vehicle(f, 101) or {}).get("held", [])) == 4),
        "Receiver": at(lambda f: f["receiver"]["free"] == 0),
        "Queue": max(held, key=lambda f: f["receiver"]["deck_queue"])["step"],
        "Truck exit": finished(runs[mode][-1], 101)["exit_step"],
        "Final": len(runs[mode]) - 1,
    }
    if mode == "held":
        result["Release"] = at(lambda f: f["receiver"]["open"])
    else:
        result["Car exit"] = finished(runs[mode][-1], 0)["exit_step"]
    return dict(sorted(result.items(), key=lambda item: item[1]))


class Study:
    seed = SEED
    event = EVENT

    def __init__(self, *, executable=None, directory=None):
        self.exe = executable or build()
        self.directory = (
            Path(directory)
            if directory is not None
            else default_directory().parent / "native-corridor-differences"
        )
        self.frames = {}
        self.configs = {}
        self.slot = 0
        for mode in MODES:
            lines = checked(self.exe, mode, self.directory)
            self.configs[mode] = json.loads(lines[0])["setup"]
            self.frames[mode] = [json.loads(line)["state"]["sample"] for line in lines]
        if any(
            self.configs["held"][k] != self.configs["open"][k]
            for k in ("layout", "demand")
        ):
            raise ValueError("Gate comparison changed the network or demand")
        self.select("held")

    def select(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown gate mode")
        self.mode = mode
        self.holds = stops(self.frames, mode)
        self.end = len(self.frames[mode]) - 1
        self.trips = {t["slot"]: t for t in self.configs[mode]["demand"]}
        self.results = {t["slot"]: t for t in self.frames[mode][-1]["outcomes"]}

    def setup(self):
        return deepcopy(self.configs[self.mode])

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Invalid corridor step")
        return deepcopy(self.frames[self.mode][step])

    def payload(self, step):
        f = self.frames[self.mode][step]
        r = f["receiver"]
        info = {
            "mode": self.mode,
            "slot": self.slot,
            "gate_open": r["open"],
            "used": r["used"],
            "deck_queue": r["deck_queue"],
            "west_open": f["west_open"],
            "phase": next(
                (
                    k.lower().replace(" ", "_")
                    for k, v in self.holds.items()
                    if v == step
                ),
                "motion",
            ),
            "passed": True,
            "matched": self.end + 1,
            "total": self.end + 1,
            **f["counts"],
        }
        for name, slot in (("car", 0), ("truck", 101)):
            v = vehicle(f, slot)
            info[name + "_claims"] = len(v["held"]) if v else 0
            info[name + "_done"] = step >= self.results[slot]["exit_step"]
        return info

    def verify(self, path):
        # Rerun the same native model, independent of the Python motion reference.
        with Path(path).open("rb") as saved:
            return compare(
                native(self.exe, self.mode, 1), saved, directory=self.directory
            )

    def report(self):
        return {
            mode: {
                "matched": len(frames),
                "stops": stops(self.frames, mode),
                "peak_deck_queue": max(f["receiver"]["deck_queue"] for f in frames),
                "car_exit": finished(frames[-1], 0)["exit_step"],
                "truck_exit": finished(frames[-1], 101)["exit_step"],
                "travel": sum(t["travel"] for t in frames[-1]["outcomes"]),
                **frames[-1]["counts"],
            }
            for mode, frames in self.frames.items()
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--mode", choices=MODES, default="held")
    args = parser.parse_args()
    study = Study()
    report = study.report()
    if args.check:
        study.select(args.mode)
        report["recording"] = study.verify(args.check)
    print(json.dumps(report, indent=2))
    if args.check and not report["recording"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
