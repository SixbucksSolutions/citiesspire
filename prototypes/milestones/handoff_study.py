"""Compare a queued merge with one owner region and a fixed two-worker split."""

import argparse
import hashlib
import json
from pathlib import Path

import native_leader
from choice_flow import PythonLookup
from handoff_workers import BOUNDARY, Team
from loop_study import Run, compare
from native_queue_study import compare as compare_bytes
from run_trace import default_directory
from sim_identity import json_bytes


def execute(workers, seed=42):
    lookup = native_leader.build().lookup()
    with Team(workers) as team:
        run = Run(lookup, seed, dispatcher=team)
    return run, team


def validate(run, team, *, boundary_at=None):
    """Reconcile actual dispatch receipts against the independent traffic ledger."""
    expected = {r["slot"]: r["id"] for r in run.trial.requests}
    if (
        set(team.threads) != set(range(team.workers))
        or len(set(team.threads.values())) != team.workers
    ):
        raise ValueError("Each region needs a distinct live worker")
    if (
        team.owners
        or team.departed != expected.keys()
        or run.exits.keys() != expected.keys()
    ):
        raise ValueError("The queue must fully drain")
    transfers = []
    prior = {}
    for step, (frame, rows) in enumerate(
        zip(run.trial.frames, team.frames, strict=True)
    ):
        active = {car["slot"]: car for car in frame["vehicles"]}
        exits = {s for s, t in run.exits.items() if t == step}
        if set(rows) != active.keys() | exits or not prior.keys() <= rows.keys():
            raise ValueError(f"Missing or duplicate movement at {step}")
        for slot, r in rows.items():
            if r.identity != expected[slot] or r.executor != prior.get(slot, 0):
                raise ValueError(f"Identity or worker continuity failed at {step}")
            if slot in exits:
                if r.owner is not None:
                    raise ValueError(f"Exit retained ownership at {step}")
                continue
            car = active[slot]
            cut = BOUNDARY if boundary_at is None else boundary_at(step)
            owner = int(team.workers == 2 and r.x >= cut)
            if (
                r.owner != owner
                or r.identity != car["id"]
                or round(r.x, 7) != car["x"]
                or list(r.lanes) != car["lanes"]
            ):
                raise ValueError(f"Invalid committed ownership at {step}")
            if r.transferred:
                transfers.append((step, slot))
        prior = {s: r.owner for s, r in rows.items() if r.owner is not None}
    slots = [slot for _, slot in transfers]
    if sorted(slots) != (sorted(expected) if team.workers == 2 else []):
        raise ValueError("Each through trip must change owners once in a split run")
    return transfers


def compare_runs(one, two, seed, directory):
    pair = compare(one, two, directory)
    verified = compare(Run(PythonLookup(), seed), one, directory)
    same_trips = one.trial.outcomes == two.trial.outcomes
    differences = [
        {**first, "comparison": name}
        for name, result in (("workers", pair), ("baseline", verified))
        if (first := result["first_difference"]) is not None
    ]
    return {
        "matched": pair["matched"],
        "total": pair["total"],
        "queries": pair["queries"],
        "matched_queries": pair["matched_queries"],
        "baseline_matched": verified["matched"],
        "same_trips": same_trips,
        "passed": pair["passed"] and verified["passed"] and same_trips,
        # Queries precede the committed turn. Prefer the worker comparison
        # only for a tie at the very same step and stage.
        "first": min(
            differences, key=lambda d: (d["step"], d["stage"] != "query"), default=None
        ),
    }


class Study:
    def __init__(self, seed=42, *, directory=None, benchmark=True):
        self.seed = seed
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "handoff-differences"
        )
        self.one, self.single = execute(1, seed)
        self.two, self.split = execute(2, seed)
        self.result = compare_runs(self.one, self.two, seed, self.directory)
        validate(self.one, self.single)
        self.transfers = validate(self.two, self.split)
        self.end = self.two.end
        crossing = next(step for step, slot in self.transfers if slot == 0)
        self.holds = {
            **self.two.trial.holds,
            "before": crossing - 1,
            "transfer": crossing,
            "receive": crossing + 1,
        }
        self.holds = dict(sorted(self.holds.items(), key=lambda kv: kv[1]))
        self.metrics = {}
        if benchmark:
            from handoff_metrics import measure

            for count, run in ((1, self.one), (2, self.two)):
                record = measure(count, seed)
                digest = hashlib.sha256(b"".join(run.turns())).hexdigest()
                if record["digest"] != digest or record["completed"] != len(run.exits):
                    raise ValueError(
                        "Measured execution differed from the displayed run"
                    )
                self.metrics[count] = record

    def setup(self):
        return self.two.setup()

    def sample(self, step):
        return self.two.sample(step)

    def payload(self, step):
        phase = next(
            (k for k, s in self.holds.items() if s == step),
            "start" if step == 0 else "motion",
        )
        counts = self.two.trial.frames[step]["counts"]
        car = self.split.frames[step].get(0)
        state = {
            "phase": phase,
            "owner": -1,
            "executor": -1,
            "held": 0,
            "crossings": sum(t <= step for t, _ in self.transfers),
            **{k: counts[k] for k in ("queued", "completed", "requested")},
            **{k: self.result[k] for k in ("matched", "total", "passed")},
        }
        if car:
            state["executor"] = car.executor
            if car.owner is not None:
                state.update(
                    owner=car.owner,
                    held=sum(1 << lane for lane in car.lanes),
                    x=round(car.x, 7),
                )
        return state

    def verify(self, path):
        one, single = execute(1, self.seed)
        two, split = execute(2, self.seed)
        result = compare_runs(one, two, self.seed, self.directory)
        if not result["passed"]:
            return result
        validate(one, single)
        validate(two, split)
        if single.frames != self.single.frames or split.frames != self.split.frames:
            raise ValueError("Worker history differs on replay")
        with Path(path).open("rb") as file:
            return compare_bytes(two.turns(), file, directory=self.directory)

    def report(self):
        def totals(run):
            return {
                "completed": len(run.exits),
                "travel_steps": sum(o["travel"] for o in run.trial.outcomes.values()),
                "waiting": run.trial.frames[-1]["counts"]["waiting"],
                "exits": run.exits,
            }

        return {
            **self.result,
            "boundary": BOUNDARY,
            "holds": self.holds,
            "transfers": self.transfers,
            "metrics": self.metrics,
            "moves": sum(map(len, self.split.frames)),
            "single": totals(self.one),
            "split": totals(self.two),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=Path, help="Export new split-run JSONL")
    parser.add_argument("--check", type=Path, help="Compare a saved window recording")
    parser.add_argument(
        "--inject", action="store_true", help="Test a missing lane in a private copy"
    )
    args = parser.parse_args()
    study = Study(args.seed)
    report = study.report()
    passed = report["passed"]
    if args.turns:
        with args.turns.open("xb") as f:
            f.writelines(study.two.turns())
    if args.check:
        report["replay"] = study.verify(args.check)
        passed &= report["replay"]["passed"]
    if args.inject:
        rows = list(study.two.turns())
        step = study.holds["transfer"]
        row = json.loads(rows[step])
        probe = next(c for c in row["state"]["sample"]["vehicles"] if c["slot"] == 0)
        probe["lanes"] = [2]
        rows[step] = json_bytes(row) + b"\n"
        fault = compare_bytes(study.one.turns(), rows, directory=study.directory)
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
