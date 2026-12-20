"""Matched synthetic lane policies; map units have no real-world calibration."""

import argparse
import json
from copy import deepcopy
from itertools import zip_longest

from choice_flow import EXIT, LANES, LENGTH, MERGE_END, MODES, STEPS, Trial
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


def measures(trial):
    rows = list(trial.outcomes.values())
    completed = [r["travel"] for r in rows if r["status"] == "completed"]
    return {
        "requested": len(rows),
        "completed": len(completed),
        "unfinished": len(rows) - len(completed),
        "total_time": sum(completed),
        "mean_time": sum(completed) / len(completed) if completed else None,
        **{
            ("brake_events" if key == "braking" else key): sum(r[key] for r in rows)
            for key in ("waiting", "braking", "required", "optional")
        },
        "peak": trial.at(trial.end)["counts"]["peak"],
    }


class Study:
    def __init__(self, seed=42, *, lookup_factory=None, requests=None):
        self.seed = seed
        self.steps = STEPS
        request_options = {} if requests is None else {"requests": requests}
        self.trials = {
            mode: Trial(seed, mode, **request_options)
            if lookup_factory is None
            else Trial(seed, mode, **request_options, lookup=lookup_factory(mode))
            for mode in MODES
        }
        base = self.trials["required"]
        for trial in self.trials.values():
            if trial.requests != base.requests:
                raise ValueError(
                    "Lane comparisons require identical demand and profiles"
                )
            slots = {r["slot"] for r in trial.requests}
            ids = {r["id"] for r in trial.requests}
            if (
                len(slots) != len(trial.requests)
                or len(ids) != len(slots)
                or set(trial.outcomes) != slots
            ):
                raise ValueError("Missing or duplicate lane identity/outcome")
            for request in trial.requests:
                row = trial.outcomes[request["slot"]]
                if row["id"] != request["id"]:
                    raise ValueError("Outcome identity differs from demand")
                if row["status"] not in ("completed", "unfinished"):
                    raise ValueError("Unknown lane outcome status")
                if (row["status"] == "completed") != (row["travel"] is not None):
                    raise ValueError("Travel must exist exactly for completed trips")
        self.end = max(t.end for t in self.trials.values())
        solo = self.trials["solo"]
        self.start = next(
            (
                f["step"]
                for f in solo.frames
                if any(
                    e.get("event") == "start"
                    and e.get("reason") == "optional"
                    and e.get("slot") == 0
                    for e in f["events"]
                )
            ),
            0,
        )
        self.finish = next(
            (
                f["step"]
                for f in solo.frames
                if f["step"] >= self.start
                and any(
                    e.get("event") == "finish"
                    and e.get("reason") == "optional"
                    and e.get("slot") == 0
                    for e in f["events"]
                )
            ),
            self.start,
        )
        candidates = [
            f["step"]
            for f in solo.frames
            if self.start < f["step"] < self.finish
            and any(v["slot"] == 0 and len(v["lanes"]) == 2 for v in f["vehicles"])
        ]
        self.middle = candidates[len(candidates) // 2] if candidates else self.start

    def at(self, mode, step):
        return self.trials[mode].at(step)

    def comparison(self, mode, slot=0):
        base, current = self.trials["required"], self.trials[mode]
        if slot not in base.outcomes:
            raise ValueError("Unknown focus slot")
        common = sorted(
            s
            for s in base.outcomes
            if base.outcomes[s]["status"]
            == current.outcomes[s]["status"]
            == "completed"
        )
        saved = {
            s: base.outcomes[s]["travel"] - current.outcomes[s]["travel"]
            for s in common
        }
        # Choose the lowest stable slot on ties. Never describe a gain as a loss.
        loss, affected = min(
            ((v, s) for s, v in saved.items() if v < 0), default=(0, None)
        )
        return {
            "paired": len(common),
            "base_time": sum(base.outcomes[s]["travel"] for s in common),
            "current_time": sum(current.outcomes[s]["travel"] for s in common),
            "gainers": sum(v > 0 for v in saved.values()),
            "losers": sum(v < 0 for v in saved.values()),
            "focus_saved": saved.get(slot),
            "others_saved": sum(v for s, v in saved.items() if s != slot),
            "net_saved": sum(saved.values()),
            "largest_loss": -loss,
            "loss_slot": affected,
            "unfinished": sum(
                r["status"] == "unfinished" for r in current.outcomes.values()
            ),
            "base_unfinished": sum(
                r["status"] == "unfinished" for r in base.outcomes.values()
            ),
            "interpretation": "single-driver intervention"
            if mode == "solo"
            else "fleet policy comparison",
        }

    def report(self):
        return {
            "seed": self.seed,
            "end": self.end,
            "steps_per_tick": self.steps,
            "units": "illustrative simulation steps; positive savings means less travel time",
            "limits": "Synthetic scenario, uncalibrated. Solo isolates driver 0 permission; mixed/all change fleet permissions. Matched travel excludes unfinished trips, whose counts remain explicit.",
            "summary": {m: measures(t) for m, t in self.trials.items()},
            "matched": {m: self.comparison(m) for m in MODES},
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Sample step outside experiment")
        result = {
            "step": step,
            **{m: deepcopy(t.at(step)) for m, t in self.trials.items()},
        }
        # Braking is an authoritative metric here; the generic exporter
        # reserves the historical key "braking" for display-only diagnostics.
        for mode in self.trials:
            counts = result[mode]["counts"]
            counts["brake_events"] = counts.pop("braking")
        if step == self.end:
            for mode, trial in self.trials.items():
                result[mode]["outcomes"] = deepcopy(
                    [trial.outcomes[s] for s in sorted(trial.outcomes)]
                )
                for outcome in result[mode]["outcomes"]:
                    outcome["brake_events"] = outcome.pop("braking")
            result["summary"] = self.report()
        return result

    def setup(self):
        return {
            "scenario": "lane_choice",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "inputs": {"version": 1, "matched": True, "policies": list(MODES)},
            "layout": {
                "length": LENGTH,
                "merge_end": MERGE_END,
                "exit": EXIT,
                "lanes": {str(k): v for k, v in LANES.items()},
            },
            "demand": deepcopy(self.trials["required"].requests),
        }

    def turns(self):
        stream = TurnStream()
        identity = {
            "schema": SCHEMA,
            "seed": self.seed,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "demo": True,
        }
        stream.consume(dict(identity, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            row = stream.consume(
                dict(
                    identity, event="choice_frame", tick=step, sample=self.sample(step)
                )
            )
            yield json_bytes(row) + b"\n"


def verify(study, directory=None):
    fresh = Study(study.seed)
    matched = 0
    for step, (a, b) in enumerate(
        zip_longest(study.turns(), fresh.turns(), fillvalue=b"")
    ):
        if a != b:
            root = (
                directory
                if directory is not None
                else default_directory().parent / "choice-differences"
            )
            return {
                "passed": False,
                "matched": matched,
                "total": study.end + 1,
                "difference": save_mismatch(a, b, step, root=root),
            }
        matched += 1
    return {"passed": matched == study.end + 1, "matched": matched, "total": matched}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    study = Study(args.seed)
    report = study.report()
    if args.check:
        report["replay"] = verify(study)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    if args.check and not report["replay"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
