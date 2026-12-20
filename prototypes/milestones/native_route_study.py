"""Compare standalone Rust route decisions against the integrated #0074 run."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from choice_flow import PythonLookup
from diversion_flow import FOCUS, MODES
from diversion_study import Run
from fixture_format import FIXTURES, SEED
from fixture_lab import changed, load
from intake_study import WINDOW, build
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import json_bytes

SOURCE = FIXTURES / "diversion.json"


def native(exe, mode, late):
    """Edit only the warning command in a disposable copy of the portable input."""
    doc = load(SOURCE, "diversion")
    with TemporaryDirectory() as root:
        path = Path(root) / "diversion.json"
        path.write_bytes(json_bytes(changed(doc) if late else doc))
        result = subprocess.run(
            [exe, path, "--diversion", mode],
            capture_output=True,
            check=True,
            timeout=60,
            creationflags=WINDOW,
        )
    return result.stdout.splitlines(keepends=True)


def reference(mode, late):
    return Run(PythonLookup(), SEED, mode, late=late).turns()


def stops(samples):
    """Follow actual native changes. Coincident closures or reports use Decision."""
    result = {}
    for s in samples:
        step = s["step"]
        if s["informed"]:
            result.setdefault("report", step)
        if "junction" in s["history"]:
            result.setdefault("approach", step)
        if s["closed"]:
            result.setdefault("closure", step)
        for event in s["events"]:
            if event["slot"] != FOCUS:
                continue
            if event["event"] == "plan" and event["bans"]:
                result["decision"] = step
            if event["event"] == "enter" and event["segment"] in ("freeway", "surface"):
                result["branch"] = step
        c = s["counts"]
        if c["queued"] and c["queued"] == c["unfinished"]:
            result.setdefault("waiting", step)
        if s["gate_open"]:
            result.setdefault("release", step)
    for key in ("report", "closure"):
        if key in result and result[key] == result.get("decision"):
            del result[key]
    result["final"] = samples[-1]["step"]
    return dict(sorted(result.items(), key=lambda item: item[1]))


def warning_comparison(early, late):
    """Exclude the authored command difference at setup when comparing traffic."""
    first = None
    for a, b in zip(early, late, strict=True):
        if a != b:
            first = a["city_tick"]
            if a["informed"] == b["informed"] or any(
                a[k] != b[k] for k in a if k != "informed"
            ):
                raise ValueError(
                    "Expected the first changed observation to be the warning"
                )
            break
    if first is None:
        raise ValueError("No changed warning")

    def timing(rows):
        return {
            "informed": next(r["city_tick"] for r in rows if r["informed"]),
            "decision": stops(rows)["decision"],
        }

    return {"first_report": first, "early": timing(early), "late": timing(late)}


class Study:
    event = "diversion_frame"

    def __init__(
        self, seed=SEED, *, mode="detour", late=True, directory=None, executable=None
    ):
        if type(seed) is not int or seed != SEED:
            raise ValueError("The portable diversion fixture requires seed 42")
        self.seed = seed
        self.exe = executable if executable is not None else build()
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "native-route-differences"
        )
        self.cases = {}
        self.comparisons = {}
        for name in MODES:
            for delayed in (False, True):
                stream = native(self.exe, name, delayed)
                result = compare(
                    reference(name, delayed), stream, directory=self.directory
                )
                if not result["passed"]:
                    raise ValueError(f"Rust {name} differs at {result['first']}")
                frames = [json.loads(line) for line in stream]
                samples = [frame["state"]["sample"] for frame in frames]
                self.cases[name, delayed] = (frames[0]["setup"], samples, result)
            early = self.cases[name, False][1]
            later = self.cases[name, True][1]
            if name == "original":
                if early != later:
                    raise ValueError("Warning changed the unrestricted control")
            else:
                self.comparisons[name] = warning_comparison(early, later)
        self.select(mode, late)

    def select(self, mode, late):
        if mode not in MODES or type(late) is not bool:
            raise ValueError("Expected a diversion mode and boolean report timing")
        self.mode = mode
        self.late = late
        self._setup, self.rows, self.result = self.cases[mode, late]
        self.final = self.rows[-1]
        self.end = self.final["step"]
        self.holds = stops(self.rows)
        self.focus_id = next(
            r["id"] for r in self._setup["demand"] if r["slot"] == FOCUS
        )
        self.timing = self.comparisons.get(mode)
        self.plans = []
        path = None
        for frame in self.rows:
            for event in frame["events"]:
                if event["event"] == "plan" and event["slot"] == FOCUS:
                    path = event["path"]
            self.plans.append(path)

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside diversion recording")
        return deepcopy(self.rows[step])

    def setup(self):
        return deepcopy(self._setup)

    def payload(self, step):
        s = self.rows[step]
        return {
            "mode": self.mode,
            "late": self.late,
            "phase": next(
                (k for k, v in self.holds.items() if v == step),
                "motion" if step else "start",
            ),
            **{
                k: s[k]
                for k in ("route", "closed", "informed", "gate_open", "city_tick")
            },
            "warn_tick": self._setup["inputs"]["warn_after_tick"]
            if self.timing
            else -1,
            "first_report": self.timing["first_report"] if self.timing else -1,
            "decision": self.holds.get("decision", -1),
            **{
                k: s["counts"][k]
                for k in ("completed", "unfinished", "unserved", "queued")
            },
            **{k: self.result[k] for k in ("matched", "total", "passed")},
        }

    def verify(self, path):
        actual = native(self.exe, self.mode, self.late)
        check = compare(
            reference(self.mode, self.late), actual, directory=self.directory
        )
        if not check["passed"]:
            return check
        with Path(path).open("rb") as file:
            return compare(actual, file, directory=self.directory)

    def fault(self):
        lines = native(self.exe, self.mode, self.late)
        step = self.holds["branch" if self.mode == "original" else "decision"]
        row = json.loads(lines[step])
        row["state"]["sample"]["route"] = "invalid"
        lines[step] = json_bytes(row) + b"\n"
        return compare(reference(self.mode, self.late), lines, directory=self.directory)

    def report(self):
        return {
            **self.result,
            "mode": self.mode,
            "warn_after_tick": self._setup["inputs"]["warn_after_tick"],
            "timing": self.timing,
            "holds": self.holds,
            "outcomes": self.final["outcomes"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="detour")
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--check", type=Path)
    parser.add_argument("--inject", action="store_true")
    args = parser.parse_args()
    study = Study(mode=args.mode, late=not args.early)
    report = study.report()
    ok = report["passed"]
    if args.check:
        report["recording"] = study.verify(args.check)
        ok &= report["recording"]["passed"]
    if args.inject:
        fault = study.fault()
        report["fault_copy"] = fault["first"]
        expected = study.holds.get("decision", study.holds.get("branch"))
        ok &= not fault["passed"] and fault["first"]["tick"] == expected
    print(json.dumps(report, indent=2, allow_nan=False))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
