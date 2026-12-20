"""Camera-independent evidence for the synthetic eastbound crossing."""

import argparse
import json
from copy import deepcopy
from itertools import combinations, zip_longest
from math import hypot
from pathlib import Path

from east_flow import DECK_END, DECK_START, GAP, STEPS, Trial
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


class Study:
    def __init__(self, seed=42, *, requests=None, movement_limit=None, dispatcher=None):
        self.seed = seed
        self.steps = STEPS
        self.trial = Trial(
            seed,
            requests=requests,
            movement_limit=movement_limit,
            dispatcher=dispatcher,
        )
        self.end = self.trial.end
        self.holds = (
            self.trial.yield_step,
            self.trial.merge_step,
            self.trial.deck_step,
            self.trial.receive_step,
            self.end,
        )

    def at(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside eastbound crossing")
        return self.trial.at(step)

    def sample(self, step):
        result = deepcopy(self.at(step))
        result["counts"]["brake_events"] = result["counts"].pop("braking")
        if step == self.end:
            result["outcomes"] = deepcopy(
                [self.trial.outcomes[s] for s in sorted(self.trial.outcomes)]
            )
            for row in result["outcomes"]:
                row["brake_events"] = row.pop("braking")
            result["summary"] = self.report()
        return result

    def setup(self):
        return {
            "scenario": "east_crossing",
            "duration": self.end,
            "steps_per_tick": self.steps,
            "inputs": {"version": 1, "motion": "required merge; fixed arrivals"},
            "layout": self.trial.layout(),
            "demand": deepcopy(self.trial.requests),
        }

    def report(self):
        requests = {r["slot"]: r for r in self.trial.requests}
        seen = {s: [] for s in requests}
        identity = len({r["id"] for r in requests.values()}) == len(requests)
        identity &= len(requests) == len(self.trial.requests)
        identity &= set(requests) == set(self.trial.outcomes)
        no_jumps = True
        continuity = True
        minimum = None
        for frame in self.trial.frames:
            vehicles = frame["vehicles"]
            identity &= len({v["slot"] for v in vehicles}) == len(vehicles)
            for v in vehicles:
                slot = v["slot"]
                if slot not in requests:
                    identity = False
                    continue
                identity &= v["id"] == requests[slot]["id"]
                expected = (
                    "approach"
                    if v["x"] < DECK_START
                    else "deck"
                    if v["x"] < DECK_END
                    else "receiving"
                )
                continuity &= v["segment"] == expected
                history = seen[slot]
                if history:
                    prior_step, prior = history[-1]
                    distance = v["x"] - prior["x"]
                    no_jumps &= frame["step"] == prior_step + 1
                    # Speeds are map units per substep, including seam crossings.
                    no_jumps &= (
                        distance >= -1e-8
                        and hypot(distance, v["y"] - prior["y"]) <= v["speed"] + 3e-7
                    )
                history.append((frame["step"], v))
            for a, b in combinations(vehicles, 2):
                if set(a["lanes"]) & set(b["lanes"]):
                    front, rear = (a, b) if a["x"] >= b["x"] else (b, a)
                    gap = front["x"] - front["length"] - rear["x"]
                    minimum = gap if minimum is None else min(minimum, gap)
        trips = []
        for slot, request in sorted(requests.items()):
            outcome = self.trial.outcomes[slot]
            identity &= outcome["id"] == request["id"]
            stages = list(dict.fromkeys(v["segment"] for _, v in seen[slot]))
            if outcome["status"] == "completed":
                continuity &= stages == ["approach", "deck", "receiving"]
            trips.append(
                {
                    **deepcopy(outcome),
                    "kind": request["kind"],
                    "observed_steps": len(seen[slot]),
                    "segments": stages,
                    "created_tick": request["created_tick"],
                    "created_substep": request["created_substep"],
                }
            )
            trips[-1]["brake_events"] = trips[-1].pop("braking")
        return {
            "seed": self.seed,
            "end": self.end,
            "steps_per_tick": self.steps,
            "checked_frames": len(self.trial.frames),
            "checks": {
                "identity_continuity": bool(identity),
                "segment_continuity": bool(continuity),
                "no_jumps": bool(no_jumps),
                "safe_gap": minimum is None or minimum >= GAP - 1e-7,
            },
            "min_gap": minimum,
            "required_gap": GAP,
            "trips": trips,
            "limits": "Synthetic uncalibrated map; checks cover every committed movement step of this fixture only.",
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
                dict(identity, event="east_frame", tick=step, sample=self.sample(step))
            )
            yield json_bytes(row) + b"\n"


def verify(study, directory=None, *, recorded_path=None):
    if recorded_path is not None:
        with Path(recorded_path).open("rb") as recorded:
            return _compare(study, recorded, directory)
    return _compare(study, study.turns(), directory)


def _compare(study, reference, directory):
    fresh = Study(study.seed)
    matched = 0
    for step, (a, b) in enumerate(zip_longest(reference, fresh.turns(), fillvalue=b"")):
        if a != b:
            root = (
                directory
                if directory is not None
                else default_directory().parent / "east-differences"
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
    if args.check and (
        not report["replay"]["passed"] or not all(report["checks"].values())
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
