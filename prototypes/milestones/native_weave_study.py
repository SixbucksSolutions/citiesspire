"""Replay two Rust lane policies and check every committed byte against Python."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from choice_flow import PythonLookup
from intake_study import WINDOW, build
from native_queue_study import compare
from passing_study import Pair, vehicle
from run_trace import default_directory
from sim_identity import json_bytes
from weave_study import Study as Weave

CASES = {
    "pass": ("--passing", "pass_frame", ("baseline", "candidate")),
    "weave": ("--weave", "weave_frame", ("open", "closed")),
}


def native(exe, case, seed):
    return subprocess.run(
        [exe, CASES[case][0], "--seed", str(seed)],
        capture_output=True,
        check=True,
        timeout=60,
        creationflags=WINDOW,
    ).stdout.splitlines(keepends=True)


def reference(case, seed):
    if case == "pass":
        return Pair(seed, True, PythonLookup).turns()
    if case == "weave":
        return Weave(seed).turns()
    raise ValueError("Unknown lane policy")


def stops(case, rows):
    """All stops come from the Rust observations, including the gap decision."""

    def event(arm, name, slot=0, reason=None):
        return next(
            s["step"]
            for s in rows
            if s[arm]
            and any(
                e["event"] == name
                and e["slot"] == slot
                and (not reason or e.get("reason") == reason)
                for e in s[arm]["events"]
            )
        )

    if case == "pass":
        release = event("candidate", "finish", reason="optional")
        start = event("candidate", "start", reason="optional")
        brake = next(
            s["step"]
            for s in rows[release:]
            if s["candidate"]
            and any(
                e["event"] == "brake" and e["slot"] != 0
                for e in s["candidate"]["events"]
            )
        )
        overtake = next(
            s["step"]
            for s in rows[start:]
            if s["candidate"]
            and (car := vehicle(s["candidate"]))
            and (truck := vehicle(s["candidate"], 1))
            and car["x"] >= truck["x"]
        )
        holds = {
            "merge": event("candidate", "finish", reason="required"),
            "reserve": start,
            "release": release,
            "brake": brake,
            "overtake": overtake,
        }
    else:
        merge = max(event(arm, "finish", 2) for arm in ("open", "closed"))
        gap = next(
            s["step"]
            for s in rows
            if (test := s["closed"]["driver"]["last_test"])
            and test["decision"] == "hold"
            and s["open"]["driver"]["outcome"] == "changing"
        )
        cutoff = next(
            s["step"]
            for s in rows
            if (test := s["closed"]["driver"]["last_test"]) and not test["eligible"]
        )
        fork = max(event(arm, "fork") for arm in ("open", "closed"))
        first_exit = min(event(arm, "complete") for arm in ("open", "closed"))
        holds = {
            "merge": merge,
            "gap": gap,
            "cutoff": cutoff,
            "fork": (fork + first_exit) // 2,
        }
    return dict(
        sorted({**holds, "final": len(rows) - 1}.items(), key=lambda item: item[1])
    )


class Study:
    def __init__(self, seed=42, *, directory=None, executable=None):
        self.seed = seed
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "native-weave-differences"
        )
        self.exe = executable if executable is not None else build()
        self.cases = {}
        for case in CASES:
            lines = native(self.exe, case, seed)
            result = compare(reference(case, seed), lines, directory=self.directory)
            if not result["passed"]:
                raise ValueError(f"Rust {case} differs at {result['first']}")
            frames = [json.loads(line) for line in lines]
            self.cases[case] = (
                frames[0]["setup"],
                [f["state"]["sample"] for f in frames],
                result,
            )
        self.select("pass")

    def select(self, case):
        if case not in CASES:
            raise ValueError("Expected pass or weave")
        self.case = case
        _, self.event, self.arms = CASES[case]
        self._setup, self.rows, self.result = self.cases[case]
        self.end = len(self.rows) - 1
        self.final = self.rows[-1]
        self.trips = {}
        self.last_counts = {}
        for key in self.arms:
            last = next(
                f[key] for f in reversed(self.rows) if f[key] and "outcomes" in f[key]
            )
            self.trips[key] = next(o for o in last["outcomes"] if o["slot"] == 0)
            self.last_counts[key] = last["counts"]
        self.focus_id = self.trips[self.arms[0]]["id"]
        if self.focus_id != self.trips[self.arms[1]]["id"]:
            raise ValueError("Unmatched driver identity")
        self.holds = stops(case, self.rows)

    def setup(self):
        return deepcopy(self._setup)

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside the lane comparison")
        return deepcopy(self.rows[step])

    def payload(self, step):
        phase = next(
            (k for k, v in self.holds.items() if v == step),
            "motion" if step else "start",
        )
        state = {
            "case": self.case,
            "phase": phase,
            **{k: self.result[k] for k in ("passed", "matched", "total")},
        }
        for prefix, key in zip(("left", "right"), self.arms, strict=True):
            frame = self.rows[step][key]
            car = vehicle(frame) if frame else None
            state[prefix + "_lane"] = car["lane"] if car else 0
            state[prefix + "_held"] = sum(1 << n for n in car["lanes"]) if car else 0
            state[prefix + "_completed"] = (
                frame["counts"] if frame else self.last_counts[key]
            )["completed"]
            if self.case == "weave":
                state[prefix + "_outcome"] = frame["driver"]["outcome"]
            elif car:
                state[prefix + "_outcome"] = (
                    "changing" if car["target"] is not None else "through"
                )
            else:
                state[prefix + "_outcome"] = (
                    "completed"
                    if not frame or 0 in frame["completed_slots"]
                    else "pending"
                )
        if self.case == "pass":
            state["saved"] = self.final["effects"]["focus_saved"]
        elif test := self.rows[step]["closed"]["driver"]["last_test"]:
            state.update(
                gap=test["front_gap"],
                needed=test["front_required"],
                rejected=test["decision"] == "hold",
            )
        return state

    def verify(self, path):
        fresh = native(self.exe, self.case, self.seed)
        result = compare(
            reference(self.case, self.seed), fresh, directory=self.directory
        )
        if not result["passed"]:
            return result
        with Path(path).open("rb") as file:
            return compare(fresh, file, directory=self.directory)

    def fault(self):
        rows = native(self.exe, self.case, self.seed)
        step = self.holds["reserve" if self.case == "pass" else "gap"]
        row = json.loads(rows[step])
        arm = "candidate" if self.case == "pass" else "open"
        car = vehicle(row["state"]["sample"][arm])
        if car is None or len(car["lanes"]) != 2:
            raise ValueError("Expected a two-lane hold")
        car["lanes"].pop()
        rows[step] = json_bytes(row) + b"\n"
        return compare(reference(self.case, self.seed), rows, directory=self.directory)

    def report(self):
        return {**self.result, "holds": self.holds, "trips": self.trips}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--case", choices=tuple(CASES))
    parser.add_argument("--check", type=Path)
    parser.add_argument(
        "--inject", action="store_true", help="Remove a reservation in a private copy"
    )
    args = parser.parse_args()
    if args.check and not args.case:
        parser.error("--check requires --case")
    s = Study(args.seed)
    report = {}
    ok = True
    for case in [args.case] if args.case else CASES:
        s.select(case)
        report[case] = s.report()
        if args.check:
            check = s.verify(args.check)
            report[case]["recording"] = check
            ok &= check["passed"]
        if args.inject:
            bad = s.fault()
            report[case]["fault_copy"] = bad["first"]
            expected = s.holds["reserve" if case == "pass" else "gap"]
            ok &= not bad["passed"] and bad["first"]["tick"] == expected
    print(json.dumps(report, allow_nan=False, indent=2))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
