"""Paired engine runs for the queued approach with one discretionary pass."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import native_leader
from choice_flow import STEPS, PythonLookup
from loop_study import Run, compare
from native_queue_study import compare as compare_bytes
from run_trace import default_directory
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


def vehicle(frame, slot=0):
    return next((v for v in frame["vehicles"] if v["slot"] == slot), None)


def paired_trips(base, current):
    """Use stable identities, include unpaired trips, count only matched times."""
    if base.requests != current.requests:
        raise ValueError("Demand or driver preferences changed")
    expected = {r["slot"]: r["id"] for r in base.requests}
    if len(set(expected.values())) != len(expected) or len(expected) != len(
        base.requests
    ):
        raise ValueError("Duplicate demand identity")
    if any(t.outcomes.keys() != expected.keys() for t in (base, current)):
        raise ValueError("Trip ledger differs from demand")
    trips = []
    for slot, identity in sorted(expected.items()):
        a, b = base.outcomes[slot], current.outcomes[slot]
        for row in (a, b):
            if row["id"] != identity or row["slot"] != slot:
                raise ValueError("Trip identity changed")
            if row["status"] not in ("completed", "unfinished") or (
                (row["status"] == "completed") != (row["travel"] is not None)
            ):
                raise ValueError("Invalid trip status or travel time")
        paired = a["status"] == b["status"] == "completed"
        trips.append(
            {
                "slot": slot,
                "id": identity,
                "base_time": a["travel"],
                "time": b["travel"],
                "saved": a["travel"] - b["travel"] if paired else None,
                "base_brakes": a["braking"],
                "brakes": b["braking"],
            }
        )
    saved = {r["slot"]: r["saved"] for r in trips if r["saved"] is not None}
    return {
        "trips": trips,
        "paired": len(saved),
        "focus_saved": saved.get(0),
        "others_saved": sum(t for slot, t in saved.items() if slot != 0),
        "net_saved": sum(saved.values()),
        "base_unfinished": sum(r["base_time"] is None for r in trips),
        "unfinished": sum(r["time"] is None for r in trips),
    }


def stops(run):
    """Derive stops from actual events and geometry, not the seed's expected times."""
    frames = run.trial.frames
    holds = {"queue": run.trial.holds["queue"], "merge": run.trial.holds["release"]}
    if run.allow_pass:

        def change(event):
            return next(
                f["step"]
                for f in frames
                if any(
                    e["slot"] == 0
                    and e["event"] == event
                    and e.get("reason") == "optional"
                    for e in f["events"]
                )
            )

        claim, release = change("start"), change("finish")
        first_brake = next(
            f["step"]
            for f in frames[release:]
            if any(e["event"] == "brake" and e["slot"] != 0 for e in f["events"])
        )
        ahead = next(
            f["step"]
            for f in frames[claim:]
            if (car := vehicle(f))
            and (truck := vehicle(f, 1))
            and car["x"] >= truck["x"]
        )
        holds.update(
            ready=claim - 1,
            claim=claim,
            dual=(claim + release) // 2,
            release=release,
            brake=first_brake,
            alongside=ahead,
        )
    holds["exit"] = run.exits[0]
    return holds


class Pair:
    """Two independent executions, a common manifest and an explicit treatment."""

    def __init__(self, seed, enabled, factory):
        if type(enabled) is not bool:
            raise ValueError("Select a boolean permission")
        self.seed = seed
        self.enabled = enabled
        self.base = Run(factory(), seed, allow_pass=False)
        self.current = Run(factory(), seed, allow_pass=enabled)
        self.effects = paired_trips(self.base.trial, self.current.trial)
        self.end = max(self.base.end, self.current.end)

    def setup(self):
        base = self.base.setup()
        current = self.current.setup()
        if base["layout"] != current["layout"]:
            raise ValueError("Unmatched road geometry")
        return {
            **base,
            "duration": self.end,
            "inputs": {"baseline": base["inputs"], "candidate": current["inputs"]},
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside the paired run")
        # A shorter run contributes no extra motion, exit events or elapsed time.
        result = {
            "step": step,
            "substep": step % STEPS,
            "baseline": self.base.sample(step) if step <= self.base.end else None,
            "candidate": self.current.sample(step)
            if step <= self.current.end
            else None,
        }
        if step == self.end:
            result["effects"] = deepcopy(self.effects)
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
                dict(host, event="pass_frame", tick=step, sample=self.sample(step))
            )
            if turn is None:
                raise ValueError("Missing committed pair")
            yield json_bytes(turn) + b"\n"


def cross_check(view, reference, directory):
    result = compare_bytes(reference.turns(), view.turns(), directory=directory)
    checks = [
        compare(a, b, directory)
        for a, b in ((reference.base, view.base), (reference.current, view.current))
    ]
    result["queries"] = sum(r["queries"] for r in checks)
    result["matched_queries"] = sum(r["matched_queries"] for r in checks)
    result["passed"] &= all(r["passed"] for r in checks)
    for arm, r in zip(("baseline", "candidate"), checks, strict=True):
        first = r["first_difference"]
        if first is None:
            continue
        # Preserve a query failure even if the resulting turn agrees. For equal
        # steps, a query precedes a committed record, then baseline precedes plan.
        selected = result["first"]
        if selected is None or (first["step"], first["stage"] != "query") < (
            selected["tick"],
            selected.get("stage") != "query",
        ):
            result["first"] = {**first, "arm": arm, "tick": first["step"]}
    return result


class Study(Pair):
    """Viewer uses the native lookup. Headless reference uses the Python lookup."""

    def __init__(self, seed=42, *, enabled=False, directory=None):
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "passing-differences"
        )
        super().__init__(seed, enabled, native_leader.build().lookup)
        self.result = cross_check(
            self, Pair(seed, enabled, PythonLookup), self.directory
        )
        self.holds = {**stops(self.current), "final": self.end}

    def payload(self, step):
        phase = next(
            (k for k, t in self.holds.items() if step == t),
            "start" if step == 0 else "motion",
        )
        left = self.base.trial.at(step)["counts"]
        f = self.current.trial.at(step)
        right = f["counts"]
        car = vehicle(f)
        return {
            "phase": phase,
            "enabled": int(self.enabled),
            "base_brakes": left["braking"],
            "brakes": right["braking"],
            "base_completed": left["completed"],
            "completed": right["completed"],
            "pass_count": right["optional"],
            "held": sum(1 << lane for lane in car["lanes"]) if car else 0,
            **{
                k: self.effects[k]
                for k in ("focus_saved", "others_saved", "net_saved", "paired")
            },
            **{k: self.result[k] for k in ("passed", "matched", "total")},
        }

    def verify(self, path):
        # Re-run the chosen inputs in both clients before checking actual disk bytes.
        reference = Pair(self.seed, self.enabled, PythonLookup)
        view = Pair(self.seed, self.enabled, native_leader.build().lookup)
        check = cross_check(view, reference, self.directory)
        if not check["passed"]:
            return check
        with Path(path).open("rb") as file:
            return compare_bytes(reference.turns(), file, directory=self.directory)

    def report(self):
        return {
            **self.result,
            "seed": self.seed,
            "enabled": self.enabled,
            "holds": self.holds,
            "baseline": self.base.report(),
            "candidate": self.current.report(),
            "effects": self.effects,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--keep-lane",
        action="store_true",
        help="Compare two independently executed controls",
    )
    parser.add_argument("--check", type=Path, help="Check the actual paired recording")
    parser.add_argument(
        "--turns", type=Path, help="Write a new reference JSONL with the Python lookup"
    )
    parser.add_argument(
        "--inject",
        action="store_true",
        help="Drop the original lane from a private copy during the pass",
    )
    args = parser.parse_args()
    if args.keep_lane and args.inject:
        parser.error("Injection requires an optional pass")
    study = Study(args.seed, enabled=not args.keep_lane)
    report = study.report()
    passed = report["passed"]
    if args.turns:
        with args.turns.open("xb") as file:
            file.writelines(Pair(args.seed, study.enabled, PythonLookup).turns())
    if args.check:
        report["replay"] = study.verify(args.check)
        passed &= report["replay"]["passed"]
    if args.inject:
        step = study.holds["claim"]
        rows = list(study.turns())
        row = json.loads(rows[step])
        car = vehicle(row["state"]["sample"]["candidate"])
        if car is None:
            raise ValueError("Missing driver")
        car["lanes"] = [1]
        rows[step] = json_bytes(row) + b"\n"
        fault = compare_bytes(study.turns(), rows, directory=study.directory)
        report["fault_copy"] = fault["first"]
        passed &= (
            not fault["passed"]
            and fault["first"] is not None
            and fault["first"]["tick"] == step
        )
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
