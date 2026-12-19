"""Matched synthetic diamond experiment; ticks are illustrative, not calibrated."""

import argparse
import json
from copy import deepcopy
from itertools import zip_longest

from diamond_flow import Trial
from diamond_network import MOVEMENTS, STOCK
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


def measures(rows):
    """Travel includes waiting; missing access never enters the travel mean."""
    completed = [r["travel"] for r in rows if r["status"] == "completed"]
    return {
        "requested": len(rows),
        "completed": len(completed),
        "unfinished": sum(r["status"] == "unfinished" for r in rows),
        "unserved": sum(r["status"] == "unserved" for r in rows),
        "waiting": sum(r["wait"] for r in rows),
        "spillback": sum(r["spillback"] for r in rows),
        "stops": sum(r["stops"] for r in rows),
        "mean": sum(completed) / len(completed) if completed else None,
        "detours": sum(r["detour"] for r in rows),
    }


class Study:
    def __init__(self, seed=42):
        self.seed = seed
        self.base = Trial(seed, STOCK)
        self.arm = Trial(seed, STOCK.without_ramp("eb_off"))
        self.end = max(self.base.end, self.arm.end)
        if self.base.requests != self.arm.requests:
            raise ValueError("Diamond comparisons require identical requests")
        self._validate()
        self.peak = max(
            range(self.end + 1), key=lambda t: self.arm.at(t)["counts"]["queued"]
        )
        approach = self.arm.outcomes[0]["planned"][0]
        departure = next(
            (
                t
                for t in range(1, self.end + 1)
                if any(
                    v["slot"] == 0 and (v["link"] != approach or v["crossing"])
                    for v in self.arm.at(t)["vehicles"]
                )
            ),
            1,
        )
        self.fork = max(0, departure - 1)

    def _validate(self):
        """Every request has one outcome; previews are legal locked actual paths."""
        for trial in (self.base, self.arm):
            expected = {r["slot"] for r in trial.requests}
            if len(expected) != len(trial.requests) or set(trial.outcomes) != expected:
                raise ValueError("Missing or duplicate diamond outcome")
            for request in trial.requests:
                row = trial.outcomes[request["slot"]]
                route = list(
                    trial.design.route(request["origin"], request["destination"]) or ()
                )
                if row["id"] != request["id"] or row["planned"] != route:
                    raise ValueError("Preview and planned identity/path disagree")
                if route and not trial.network.legal(tuple(route)):
                    raise ValueError("Illegal preview path")
                actual = row["path"]
                if actual != route[: len(actual)]:
                    raise ValueError("Vehicle left its locked lane route")
                if row["status"] == "completed":
                    if actual != route or not route or row["travel"] is None:
                        raise ValueError("Incomplete completed trip")
                elif row["status"] == "unserved":
                    if route or actual:
                        raise ValueError("Unserved vehicle was admitted")
                elif row["status"] != "unfinished" or not route:
                    raise ValueError("Unknown trip status")

    @staticmethod
    def _peak(trial, slots):
        peak = 0
        # Events mark completion; a vehicle absent before admission is off-map.
        entered = set()
        for frame in trial.frames:
            active = {v["slot"]: v for v in frame["vehicles"]}
            entered.update(active)
            count = sum(
                bool(active[s]["stopped"])
                if s in active
                else s not in entered
                and trial.outcomes[s]["status"] != "unserved"
                and r["arrival"] <= frame["tick"]
                for r in trial.requests
                if (s := r["slot"]) in slots
            )
            peak = max(peak, count)
        return peak

    def movement(self, origin, destination):
        if (origin, destination) not in MOVEMENTS:
            raise ValueError("Choose one of the twelve directed movements")
        result = {}
        for name, trial in (("base", self.base), ("arm", self.arm)):
            slots = {
                r["slot"]
                for r in trial.requests
                if (r["origin"], r["destination"]) == (origin, destination)
            }
            result[name] = {
                "path": list(trial.design.route(origin, destination) or ()),
                **measures([trial.outcomes[s] for s in sorted(slots)]),
                "peak": self._peak(trial, slots),
            }
        return result

    def report(self):
        common = [
            s
            for s in sorted(self.base.outcomes)
            if self.base.outcomes[s]["status"] == "completed"
            and self.arm.outcomes[s]["status"] == "completed"
        ]
        base_time = sum(self.base.outcomes[s]["travel"] for s in common)
        arm_time = sum(self.arm.outcomes[s]["travel"] for s in common)
        return {
            "seed": self.seed,
            "units": "illustrative ticks",
            "end": self.end,
            "fork": self.fork,
            "peak": self.peak,
            "base": measures(list(self.base.outcomes.values())),
            "arm": measures(list(self.arm.outcomes.values())),
            "movements": [
                {"origin": o, "destination": d, **self.movement(o, d)}
                for o, d in MOVEMENTS
            ],
            "matched": {
                "count": len(common),
                "base_travel": base_time,
                "arm_travel": arm_time,
                "net_time": arm_time - base_time,
            },
        }

    def sample(self, tick):
        if type(tick) is not int or not 0 <= tick <= self.end:
            raise ValueError("Sample tick outside experiment")
        result = {
            "tick": tick,
            "base": deepcopy(self.base.at(tick)),
            "arm": deepcopy(self.arm.at(tick)),
        }
        if tick == self.end:
            for name, trial in (("base", self.base), ("arm", self.arm)):
                result[name]["outcomes"] = deepcopy(
                    [trial.outcomes[s] for s in sorted(trial.outcomes)]
                )
        return result

    def setup(self):
        return {
            "scenario": "diamond",
            "duration": self.end,
            "inputs": {"version": 1, "edit": "remove eb_off", "matched": True},
            "layout": {
                "base": self.base.design.snapshot(),
                "arm": self.arm.design.snapshot(),
            },
            "demand": deepcopy(self.base.requests),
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
        for tick in range(self.end + 1):
            row = stream.consume(
                dict(
                    identity, event="diamond_frame", tick=tick, sample=self.sample(tick)
                )
            )
            yield json_bytes(row) + b"\n"


def verify(study, directory=None):
    fresh = Study(study.seed)
    matched = 0
    for tick, (a, b) in enumerate(
        zip_longest(study.turns(), fresh.turns(), fillvalue=b"")
    ):
        if a != b:
            root = (
                directory
                if directory is not None
                else default_directory().parent / "diamond-differences"
            )
            return {
                "passed": False,
                "matched": matched,
                "total": study.end + 1,
                "difference": save_mismatch(a, b, tick, root=root),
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
    proof = verify(study) if args.check else None
    if proof:
        report["replay"] = proof
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    if proof and not proof["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
