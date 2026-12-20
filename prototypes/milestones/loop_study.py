"""Compare independently executed Python and Rust lookups in one queued merge."""

import argparse
import json
from copy import deepcopy
from itertools import zip_longest
from pathlib import Path

import native_leader
from choice_flow import ACCEL, BRAKE, CHANGE, MERGE_END, PythonLookup, StepDispatcher
from loop_flow import GAP, LENGTH, OPEN_STEP, STEPS, STOP_X, Trial
from native_study import RecordingLookup, difference, query_values
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import creation, json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


class Run:
    """One fresh simulation. The backend does not enter the turn contract."""

    def __init__(
        self,
        lookup,
        seed=42,
        *,
        dispatcher: StepDispatcher | None = None,
        allow_pass: bool | None = None,
    ):
        self.seed = seed
        self.allow_pass = allow_pass
        self.queries = []
        self.trial = Trial(
            RecordingLookup(lookup, self.queries),
            seed=seed,
            dispatcher=dispatcher,
            allow_pass=allow_pass,
        )
        self.end = self.trial.end
        self.exits = {}
        for frame in self.trial.frames:
            for event in frame["events"]:
                if event["event"] == "complete":
                    self.exits[event["slot"]] = frame["step"]

    def setup(self):
        passing = self.allow_pass is not None
        return {
            "scenario": "passing_lane" if passing else "queued_merge",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "demand": deepcopy(self.trial.requests),
            "layout": {
                "lanes": [
                    {
                        "lane": lane,
                        "end": end,
                        **creation(
                            self.seed,
                            "lane",
                            lane,
                            created_tick=0,
                            world="queued_merge",
                        ),
                    }
                    for lane, end in (
                        ((1, LENGTH), (2, LENGTH), (3, MERGE_END))
                        if passing
                        else ((2, LENGTH), (3, MERGE_END))
                    )
                ],
                "stop_x": STOP_X,
            },
            "inputs": {
                "model": "passing-lane-v001" if passing else "queued-merge-v1",
                "open_step": OPEN_STEP,
                "motion": "solo" if self.allow_pass else "required",
                "gap": GAP,
                "change": CHANGE,
                "rear_exit": True,
                "acceleration": ACCEL,
                "brake_limit": BRAKE,
                **(
                    {
                        "allow_pass": self.allow_pass,
                        "optional_slot": 0,
                        "optional_horizon": LENGTH,
                        "required_start": 55,
                        "optional_room_gain": 20,
                        "brake_start_delta": 0.025,
                        "identity_world": "queued_merge",
                    }
                    if passing
                    else {}
                ),
            },
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside the queued merge")
        sample = deepcopy(self.trial.frames[step])
        sample["substep"] = step % STEPS
        # The shared trace format drops the renderer's transient 'braking' flag.
        counts = sample["counts"]
        counts["brake_events"] = counts.pop("braking")
        sample["closed"] = step < OPEN_STEP
        sample["exits"] = [
            {
                "slot": slot,
                "id": self.trial.outcomes[slot]["id"],
                "step": self.exits[slot],
            }
            for slot in sample["completed_slots"]
        ]
        if step == self.end:
            trips = []
            for slot in sorted(self.trial.outcomes):
                trip = self.trial.outcomes[slot].copy()
                trip["brake_events"] = trip.pop("braking")
                trips.append(trip)
            sample["outcomes"] = trips
        return sample

    def turns(self):
        projection = TurnStream()
        host = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
        }
        projection.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            turn = projection.consume(
                dict(host, event="loop_frame", tick=step, sample=self.sample(step))
            )
            if turn is None:
                raise ValueError("Missing queued merge projection")
            yield json_bytes(turn) + b"\n"

    def report(self):
        frames = self.trial.frames
        return {
            "steps": self.end + 1,
            "peak_queue": frames[-1]["counts"]["peak"],
            "peak_stopped": max(
                sum(v["stopped"] for v in f["vehicles"]) for f in frames
            ),
            "brake_events": frames[-1]["counts"]["braking"],
            "completed": len(self.exits),
            "requested": len(self.trial.requests),
            "exits": self.sample(self.end)["exits"],
        }


def compare(reference, candidate, directory=None):
    """Compare query order and committed records, retaining the earliest discrepancy."""
    first = None
    queries = matched_queries = total = matched = 0
    for a, b in zip_longest(reference.queries, candidate.queries):
        queries += 1
        if a == b:
            matched_queries += 1
        elif first is None:
            step = min(q.step for q in (a, b) if q is not None)
            first = (
                step,
                "query",
                json_bytes(query_values(a)),
                json_bytes(query_values(b)),
            )
    for step, (left, right) in enumerate(
        zip_longest(reference.turns(), candidate.turns(), fillvalue=b"")
    ):
        total += 1
        if left == right:
            matched += 1
        elif first is None or step < first[0]:
            first = (step, "turn", left, right)
    detail = None
    if first is not None:
        step, stage, left, right = first
        detail = difference(left, right, step, "rust")
        detail["stage"] = stage
        root = (
            directory
            if directory is not None
            else default_directory().parent / "merge-differences"
        )
        detail.update(save_mismatch(left, right, step, root=root))
    return {
        "matched": matched,
        "total": total,
        "queries": queries,
        "matched_queries": matched_queries,
        "passed": first is None and total > 0 and queries > 0,
        "first_difference": detail,
    }


class Study:
    def __init__(self, seed=42, *, directory=None):
        self.seed = seed
        self.python = Run(PythonLookup(), seed)
        self.rust = Run(native_leader.build().lookup(), seed)
        self.end = self.python.end
        self.result = compare(self.python, self.rust, directory)
        self.holds = self.python.trial.holds

    def setup(self):
        return self.python.setup()

    def sample(self, step):
        return self.python.sample(step)

    def payload(self, step):
        frame = self.python.trial.frames[step]
        counts = frame["counts"]
        exits = self.python.exits
        phase = next(
            (key for key, s in self.holds.items() if s == step),
            "start" if step == 0 else "motion",
        )
        return {
            "phase": phase,
            "blocked": step < OPEN_STEP,
            "held": sum(len(v["lanes"]) == 2 for v in frame["vehicles"]),
            "queued": counts["queued"],
            "offmap": counts["offmap"],
            "stopped": counts["queued"] - counts["offmap"],
            "completed": counts["completed"],
            "requested": counts["requested"],
            "brakes": counts["braking"],
            "car_exit": exits[0] if exits.get(0, self.end + 1) <= step else -1,
            "truck_exit": exits[1] if exits.get(1, self.end + 1) <= step else -1,
            **{k: v for k, v in self.result.items() if k != "first_difference"},
        }

    def report(self):
        return {
            "lookup_only": "Both runs use the same Python motion loop. Only the leader search changes.",
            "case": "queued-merge-v1",
            "open_step": OPEN_STEP,
            "holds": self.holds,
            "python": self.python.report(),
            "rust": self.rust.report(),
            **self.result,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backend", choices=("compare", "python", "rust"), default="compare"
    )
    parser.add_argument(
        "--turns",
        type=Path,
        help="Write a new JSONL file with the selected run (Python for compare).",
    )
    args = parser.parse_args()
    if args.backend == "compare":
        study = Study()
        run = study.python
        report = study.report()
    else:
        run = Run(
            PythonLookup()
            if args.backend == "python"
            else native_leader.build().lookup()
        )
        report = {args.backend: run.report()}
    if args.turns:
        with args.turns.open("xb") as output:
            output.writelines(run.turns())
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    if report.get("passed") is False:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
