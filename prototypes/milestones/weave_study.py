"""Paired, step-synchronous observations of the last legal lane change."""

import argparse
import json
from copy import deepcopy
from itertools import zip_longest
from pathlib import Path

from choice_flow import BRAKE, CHANGE
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import creation, json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream
from weave_flow import FORK, GAP, LENGTH, MERGE_END, STEPS, Trial

CASES = ("open", "closed")


def event_step(trial, event, slot):
    return next(
        f["step"]
        for f in trial.frames
        if any(e["event"] == event and e["slot"] == slot for e in f["events"])
    )


def observation(trial):
    """Keep gap tests before motion distinct from bumper gaps after motion."""
    tests = {row["step"]: row for row in trial.holds}
    checked = None
    brakes = 0
    outcome = "approaching"
    rows = []
    for frame in trial.frames:
        step = frame["step"]
        test = tests.get(step)
        if test is not None:
            checked = test
            if not test["eligible"]:
                outcome = "committed"
        for event in frame["events"]:
            if event["slot"] != 0:
                continue
            if event["event"] == "brake":
                brakes += 1
            elif event["event"] == "start":
                outcome = "changing"
            elif event["event"] == "finish":
                outcome = "committed"
            elif event["event"] == "fork":
                outcome = "exit" if event["lane"] == 2 else "missed"
        car = next((v for v in frame["vehicles"] if v["slot"] == 0), None)
        gap = None
        if car:
            gap = min(
                (
                    v["x"] - v["length"] - car["x"]
                    for v in frame["vehicles"]
                    if v is not car
                    and v["x"] >= car["x"]
                    and set(car["lanes"]).intersection(v["lanes"])
                ),
                default=None,
            )
        rows.append(
            {
                "lane": car["lane"] if car else None,
                "lanes": car["lanes"] if car else [],
                "speed": car["speed"] if car else None,
                "gap": None if gap is None else round(gap, 7),
                "brake_events": brakes,
                "outcome": outcome,
                "last_test": checked,
            }
        )
    return rows


class Study:
    def __init__(self, seed=42):
        self.seed = seed
        self.trials = {key: Trial(key, seed=seed) for key in CASES}
        self.probes = {key: observation(t) for key, t in self.trials.items()}
        self.arrivals = {
            k: next(r["arrival"] for r in t.requests if r["slot"] == t.changed_slot)
            for k, t in self.trials.items()
        }
        a, b = self.trials.values()
        self.end = max(a.end, b.end)
        # Pause when both branches are visible, keeping the actual crossing
        # steps on the events. The first front crossing still hugs the fork.
        both_crossed = max(event_step(t, "fork", 0) for t in (a, b))
        first_departure = min(event_step(t, "complete", 0) for t in (a, b))
        self.holds = {
            "merge": max(event_step(t, "finish", t.changed_slot) for t in (a, b)),
            "decision": a.holds[0]["step"],
            "cutoff": next(v["step"] for v in b.holds if not v["eligible"]),
            "fork": (both_crossed + first_departure) // 2,
            "final": self.end,
        }

    def setup(self):
        return {
            "scenario": "exit_weave",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "layout": {
                "merge_end": MERGE_END,
                "last_start": self.trials["open"].cutoff,
                "fork": FORK,
                "length": LENGTH,
                "lanes": [
                    {
                        "lane": i,
                        **creation(
                            self.seed, "lane", i, created_tick=0, world="exit_weave"
                        ),
                        "role": role,
                    }
                    for i, role in ((1, "through"), (2, "exit"), (3, "ramp"))
                ],
            },
            "inputs": {
                "model": "exit-weave-v1",
                "gap": GAP,
                "brake_limit": BRAKE,
                "change_distance": CHANGE,
                "rear_exit": True,
                "requests": {k: deepcopy(t.requests) for k, t in self.trials.items()},
            },
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside weave comparison")
        sample = {"step": step, "substep": step % STEPS}
        for key, t in self.trials.items():
            row = deepcopy(t.at(step))
            # A finished side stays drained without repeating its last exit.
            if step > t.end:
                row.update(step=step, events=[])
            row["counts"]["brake_events"] = row["counts"].pop("braking")
            row["driver"] = deepcopy(self.probes[key][min(step, t.end)])
            if step == t.end:
                row["outcomes"] = []
                for slot in sorted(t.outcomes):
                    trip = deepcopy(t.outcomes[slot])
                    trip["brake_events"] = trip.pop("braking")
                    row["outcomes"].append(trip)
            sample[key] = row
        return sample

    def payload(self, step):
        phase = next(
            (k for k, s in self.holds.items() if s == step),
            "start" if step == 0 else "motion",
        )
        state = {"phase": phase, "requested": len(self.trials["open"].requests)}
        for key, t in self.trials.items():
            v = self.probes[key][min(step, t.end)]
            state.update(
                {
                    key + "_lane": v["lane"] or 0,
                    key + "_dual": len(v["lanes"]) == 2,
                    key + "_brakes": v["brake_events"],
                    key + "_gap": v["gap"] if v["gap"] is not None else -1,
                    key + "_outcome": v["outcome"],
                    key + "_completed": t.at(step)["counts"]["completed"],
                    key + "_arrival": self.arrivals[key],
                }
            )
        return state

    def report(self):
        cases = {}
        for key, t in self.trials.items():
            first = t.holds[0]
            cases[key] = {
                "ramp_arrival": self.arrivals[key],
                "first_test": first,
                "eligible_attempts": sum(h["eligible"] for h in t.holds),
                "route_result": t.outcomes[0]["route_result"],
                "vehicle_id": t.outcomes[0]["id"],
                "brake_steps": [
                    f["step"]
                    for f in t.frames
                    if any(
                        e["event"] == "brake" and e["slot"] == 0 for e in f["events"]
                    )
                ],
                "fork_step": event_step(t, "fork", 0),
                "exit_step": event_step(t, "complete", 0),
                "departed": t.frames[-1]["counts"]["completed"],
                "requested": len(t.requests),
            }
        return {"seed": self.seed, "holds": self.holds, "cases": cases}

    def turns(self):
        stream = TurnStream()
        identity = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
        }
        stream.consume(dict(identity, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            row = stream.consume(
                dict(identity, event="weave_frame", tick=step, sample=self.sample(step))
            )
            if row is None:
                raise ValueError("Missing weave frame")
            yield json_bytes(row) + b"\n"


def verify(seed, recorded_path, *, directory=None):
    """Compare the actual window stream to fresh runs with no playback controls."""
    fresh = Study(seed)
    root = (
        Path(directory)
        if directory is not None
        else default_directory().parent / "weave-differences"
    )
    total = fresh.end + 1
    with Path(recorded_path).open("rb") as recorded:
        for step, (a, b) in enumerate(
            zip_longest(recorded, fresh.turns(), fillvalue=b"")
        ):
            if a != b:
                return {
                    "passed": False,
                    "matched": step,
                    "total": max(total, step + 1),
                    "difference": save_mismatch(a, b, step, root=root),
                }
    return {"passed": True, "matched": total, "total": total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--turns", type=Path, help="Write a new paired JSONL recording."
    )
    parser.add_argument(
        "--check", type=Path, help="Compare an existing recording with fresh runs."
    )
    args = parser.parse_args()
    study = Study(args.seed)
    if args.turns:
        with args.turns.open("xb") as target:
            target.writelines(study.turns())
    result = study.report()
    if args.check:
        result["replay"] = verify(args.seed, args.check)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    if args.check and not result["replay"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
