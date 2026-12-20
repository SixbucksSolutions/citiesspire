"""Compare #0076's single owner and two spatial cuts on the same merge burst."""

import argparse
import json
from pathlib import Path

from busy_flow import POLICIES, TRANSFER, Run
from loop_study import compare
from native_queue_study import compare as compare_bytes
from run_trace import default_directory
from sim_identity import json_bytes
from weave_study import event_step


def check_runs(runs, directory):
    """Compare both split executions directly with one worker."""
    reference = runs["one"]
    checks = {}
    for policy in ("fixed", "shifted"):
        run = runs[policy]
        checks[policy] = compare(reference, run, directory)
        if (
            reference.trial.outcomes != run.trial.outcomes
            or reference.exits != run.exits
        ) and checks[policy]["passed"]:
            raise ValueError("Trip ledger disagrees with the replay")
    differences = [
        dict(first, policy=k)
        for k, v in checks.items()
        if (first := v["first_difference"])
    ]
    return {
        "passed": all(v["passed"] for v in checks.values()),
        "matched": min(v["matched"] for v in checks.values()),
        "total": max(v["total"] for v in checks.values()),
        "ids": len(reference.exits),
        "queries": len(reference.queries),
        "claims": sum(
            len(v["lanes"]) == 2 for f in reference.trial.frames for v in f["vehicles"]
        ),
        "comparisons": checks,
        "first": min(
            differences, key=lambda d: (d["step"], d["stage"] != "query"), default=None
        ),
    }


def owner_fields(frame):
    focus = frame.get(0)
    return {
        "owner": focus.owner if focus and focus.owner is not None else -1,
        "executor": focus.executor if focus else -1,
        "held": sum(1 << lane for lane in focus.lanes)
        if focus and focus.owner is not None
        else 0,
        "a": sum(r.owner == 0 for r in frame.values()),
        "b": sum(r.owner == 1 for r in frame.values()),
    }


class Study:
    def __init__(self, seed=42, *, directory=None, benchmark=True):
        self.seed = seed
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "busy-differences"
        )
        self.runs = {
            k: Run(k, seed, benchmark=benchmark and k != "one") for k in POLICIES
        }
        self.result = check_runs(self.runs, self.directory)
        self.fixed = self.runs["fixed"].team
        self.run = self.runs["shifted"]
        self.shifted = self.run.team
        self.focus_id = self.run.trial.outcomes[0]["id"]
        self.end = self.run.end
        trial = self.run.trial
        self.holds = {
            "peak": max(
                range(self.end + 1), key=lambda i: trial.frames[i]["counts"]["queued"]
            ),
            "reserve": event_step(trial, "start", 0),
            "before": TRANSFER - 1,
            "transfer": TRANSFER,
            "receive": TRANSFER + 1,
            "release": event_step(trial, "finish", 0),
            "exit": self.run.exits[0],
            "final": self.end,
        }
        self.metrics = (
            {k: self.runs[k].clock.report() for k in ("fixed", "shifted")}
            if benchmark
            else {}
        )
        if self.result["passed"]:
            self.check_shift()

    def check_shift(self):
        """A dispatch-only difference must occur while both reservations are live."""
        if self.fixed.frames[:TRANSFER] != self.shifted.frames[:TRANSFER]:
            raise ValueError("Worker assignments diverged before the shift")
        for slot, lanes in ((0, (1, 2)), (3, (3, 2))):
            for step in range(TRANSFER - 1, TRANSFER + 2):
                original = self.fixed.frames[step][slot]
                changed = self.shifted.frames[step][slot]
                if (
                    original.owner != 0
                    or original.executor != 0
                    or original.lanes != lanes
                    or changed.lanes != lanes
                    or changed.identity != original.identity
                    or changed.executor != int(step > TRANSFER)
                    or changed.owner != int(step >= TRANSFER)
                ):
                    raise ValueError(f"Transfer failed for slot {slot} at step {step}")

    def setup(self):
        return self.run.setup()

    def sample(self, step):
        return self.run.sample(step)

    def vehicles(self, step, *, shifted):
        """Render each independently executed snapshot, including on mismatch."""
        run = self.run if shifted else self.runs["fixed"]
        return run.sample(step)["vehicles"]

    def payload(self, step):
        frame = self.run.trial.frames[step]
        fixed = owner_fields(self.fixed.frames[step])
        shifted = owner_fields(self.shifted.frames[step])
        car = self.shifted.frames[step].get(0)
        return {
            "phase": next(
                (k for k, t in self.holds.items() if t == step),
                "motion" if step else "start",
            ),
            "boundary": self.shifted.boundary(step),
            **{"fixed_" + k: v for k, v in fixed.items()},
            **{k: shifted[k] for k in ("owner", "executor", "held")},
            "load_a": shifted["a"],
            "load_b": shifted["b"],
            "crossings": sum(t <= step for t, _ in self.run.transfers),
            **({"x": round(car.x, 7)} if car and car.owner is not None else {}),
            **{k: frame["counts"][k] for k in ("completed", "requested", "queued")},
            **{k: self.result[k] for k in ("matched", "total", "passed")},
        }

    def verify(self, path):
        fresh = Study(self.seed, directory=self.directory, benchmark=False)
        if not fresh.result["passed"]:
            return fresh.result
        for k in POLICIES:
            if fresh.runs[k].team.frames != self.runs[k].team.frames:
                raise ValueError(f"{k} ownership history changed on replay")
        with Path(path).open("rb") as saved:
            return compare_bytes(
                fresh.runs["one"].turns(), saved, directory=self.directory
            )

    def report(self):
        return {
            **self.result,
            "metrics": self.metrics,
            "holds": self.holds,
            "before": self.payload(TRANSFER - 1),
            "transfer": self.payload(TRANSFER),
            "receive": self.payload(TRANSFER + 1),
            "final": self.payload(self.end),
            "moved_slots": sorted(s for t, s in self.run.transfers if t == TRANSFER),
            "transfers": {k: len(r.transfers) for k, r in self.runs.items()},
        }

    def fault_copy(self):
        rows = list(self.run.turns())
        row = json.loads(rows[TRANSFER])
        car = next(v for v in row["state"]["sample"]["vehicles"] if v["slot"] == 0)
        car["lanes"] = [2]
        rows[TRANSFER] = json_bytes(row) + b"\n"
        return compare_bytes(self.runs["one"].turns(), rows, directory=self.directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument(
        "--inject", action="store_true", help="Lose one reservation in a private copy"
    )
    args = parser.parse_args()
    study = Study(args.seed)
    report = study.report()
    passed = report["passed"]
    if args.turns:
        with args.turns.open("xb") as f:
            f.writelines(study.run.turns())
    if args.check:
        report["replay"] = study.verify(args.check)
        passed &= report["replay"]["passed"]
    if args.inject:
        fault = study.fault_copy()
        report["fault_copy"] = fault["first"]
        passed &= (
            not fault["passed"]
            and fault["first"] is not None
            and fault["first"]["tick"] == TRANSFER
        )
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
