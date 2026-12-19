"""A paired lane closure with finite queues and deterministic local handoffs."""

import argparse
import math
import sys
from collections import Counter
from itertools import zip_longest
from time import perf_counter_ns

from crossing_flow import DECK_TIME, HEADWAY, STEPS, TICKS
from demand_study import generate, sites
from roadworks_bridge import ACCESS_LIMIT, CLOSE, DRAIN_LIMIT, REOPEN, SPACE
from roadworks_exit import DIRECTIONS
from roadworks_workers import Team
from run_trace import SCHEMA, default_directory
from scaling_study import save_mismatch
from signal_study import Timing
from sim_identity import creation, json_bytes
from trace_ids import new_run_id, new_session_id
from turn_export import TurnStream

CAPACITY = 5
CASES = ("open", "works")


def demand(seed):
    trips = generate(seed, sites(seed, "base"))
    for t in trips:
        t["created_tick"], t["created_substep"] = divmod(
            round(t["arrival"] * STEPS), STEPS
        )
    return trips


def layout(seed, works, capacity):
    return {
        "version": "citiesspire.roadworks.v1",
        "capacity": capacity,
        "access_capacity": ACCESS_LIMIT,
        "spacing": SPACE,
        "headway": HEADWAY,
        "deck_time": DECK_TIME,
        "signal_plan": Timing().snapshot(),
        "closure": {
            "route": "bay",
            "direction": "out",
            "lane": 2,
            "first_tick": CLOSE,
            "reopen_tick": REOPEN,
        }
        if works
        else None,
        "nodes": [
            dict(
                creation(seed, "junction", ("crossing", d, n), created_tick=0),
                direction=d,
                position=n,
            )
            for d in DIRECTIONS
            for n in ("upstream", "downstream")
        ],
        "segments": [
            dict(
                creation(
                    seed, "road_segment", ("crossing", r, d, lane), created_tick=0
                ),
                route=r,
                direction=d,
                lane=lane,
            )
            for r in ("bay", "gate")
            for d in DIRECTIONS
            for lane in (1, 2)
        ],
    }


class Trial:
    def __init__(self, team, seed, case, requests, capacity=CAPACITY):
        if case not in CASES or type(capacity) is not int or capacity < 1:
            raise ValueError("Invalid experiment settings")
        self.seed = seed
        self.case = case
        self.works = case == "works"
        self.capacity = capacity
        self.requests = requests
        self.by_id = {v["id"]: v for v in requests}
        self.by_slot = {v["slot"]: v for v in requests}
        if len(self.by_slot) != len(requests) or len(self.by_id) != len(requests):
            raise ValueError("Nonunique trip slots or identities")
        self.unserved = {i for i, v in self.by_id.items() if not v["access_ticks"]}
        served = [v for v in requests if v["id"] not in self.unserved]
        self.done = {}
        self.handoffs = {}
        self.received = set()
        self.rerouted = []
        self.routes = {}
        self.frames = []
        self.wait_done = 0
        self.execution_ns = 0
        self.setup = {
            "scenario": "roadworks",
            "case": case,
            "steps_per_tick": STEPS,
            "demand": requests,
            "layout": layout(seed, self.works, capacity),
            "inputs": {
                "sites": sites(seed, "base"),
                "unserved": sorted(self.unserved),
                "checkpoint": TICKS,
            },
        }
        team.reset(seed, served, self.works, capacity)
        zeros = dict.fromkeys(DIRECTIONS, 0)
        free = dict.fromkeys(DIRECTIONS, capacity)
        initial = [
            dict(
                s,
                stage="approach",
                route=None,
                lane=None,
                progress=0.0,
                stopped=False,
                wait_steps=0,
            )
            for s in served
            if s["arrival"] == 0
        ]
        self.commit(
            0,
            {
                "vehicles": initial,
                "events": [],
                "transfers": [],
                "blocked_now": 0,
                "blocked_steps": 0,
                "held_steps": 0,
                "full_steps": 0,
                "access_used": zeros,
                "deck_samples": [],
                "held_at_green": [],
                "junctions": [],
            },
            {"vehicles": [], "departures": [], "junctions": [], "events": []},
            free,
            free,
        )
        tick = 0
        for tick in range(1, DRAIN_LIMIT + 1):
            start = perf_counter_ns()
            result = team.advance(tick)
            self.execution_ns += perf_counter_ns() - start
            self.commit(tick, *result)
            if tick >= TICKS and len(self.done) == len(served):
                break
        if (
            self.by_id.keys() - self.unserved != self.done.keys()
            or self.handoffs.keys() != self.received
        ):
            raise RuntimeError("Drain limit reached with incomplete traffic")
        self.end = tick
        self.setup["duration"] = tick
        self.travel = {
            i: (d["exit_step"] - round(self.by_id[i]["arrival"] * STEPS)) / STEPS
            for i, d in self.done.items()
        }
        ordered = sorted(self.travel.values())
        self.stats = {
            **self.frames[-1]["counts"],
            "at_90": self.frames[TICKS]["counts"]["completed"],
            "checkpoint": self.frames[TICKS]["counts"],
            "exits_per_tick": self.frames[TICKS]["counts"]["completed"] / TICKS,
            "peak_blocked": max(
                f["counts"]["blocked"] for f in self.frames[: TICKS + 1]
            ),
            "peak_entry": max(f["counts"]["entry"] for f in self.frames[: TICKS + 1]),
            "mean": sum(ordered) / len(ordered) if ordered else None,
            "p95": ordered[math.ceil(len(ordered) * 0.95) - 1] if ordered else None,
            "last_exit": max(
                (d["exit_step"] / STEPS for d in self.done.values()), default=None
            ),
            "out": sum(s["direction"] == "out" for s in self.done.values()),
            "in": sum(s["direction"] == "in" for s in self.done.values()),
        }

    def commit(self, tick, up, down, credits, free):
        if self.frames and credits != self.frames[-1]["free"]:
            raise RuntimeError("Stale downstream capacity")
        previous = self.handoffs.keys() - self.received
        arrivals = [e["id"] for e in down["events"] if e["event"] == "received"]
        if len(arrivals) != len(previous) or set(arrivals) != previous:
            raise RuntimeError("Missing or duplicate transfer")
        self.received.update(arrivals)
        for s in up["transfers"]:
            if s["id"] in self.handoffs:
                raise RuntimeError("Duplicate crossing")
            self.handoffs[s["id"]] = s["transfer_step"]
        for e in up["events"]:
            if e["event"] == "rerouted":
                self.rerouted.append(e["id"])
            if e["event"] in ("route chosen", "rerouted"):
                self.routes[e["id"]] = e["route"]
        for d in down["departures"]:
            if d["id"] not in self.received or d["id"] in self.done:
                raise RuntimeError("Duplicate or unknown exit")
            self.done[d["id"]] = d
            self.wait_done += d["wait_steps"]
        vehicles = sorted(
            up["vehicles"] + up["transfers"] + down["vehicles"], key=lambda v: v["slot"]
        )
        due = (
            {i for i, v in self.by_id.items() if v["arrival"] <= tick}
            - self.unserved
            - self.done.keys()
        )
        if {v["id"] for v in vehicles} != due or len(vehicles) != len(due):
            raise RuntimeError("Vehicle lost or present in multiple partitions")
        receiving = Counter(v["direction"] for v in up["transfers"] + down["vehicles"])
        if any(
            free[d] + receiving[d] != self.capacity
            or not 0 <= free[d] <= self.capacity
            or not 0 <= up["access_used"][d] <= ACCESS_LIMIT
            for d in DIRECTIONS
        ):
            raise RuntimeError("Inconsistent storage accounting")
        counts = {
            "requested": len(self.requests),
            "completed": len(self.done),
            "unfinished": len(self.requests) - len(self.done) - len(self.unserved),
            "unserved": len(self.unserved),
            "rerouted": len(self.rerouted),
            "handed_off": len(self.handoffs),
            "blocked": up["blocked_now"],
            "blocked_ticks": up["blocked_steps"] / STEPS,
            "held_green": up["held_steps"] / STEPS,
            "full_entry": up["full_steps"] / STEPS,
            "entry": sum(s["stage"] == "waiting" for s in vehicles),
            "waiting": (self.wait_done + sum(s["wait_steps"] for s in vehicles))
            / STEPS,
            "gate": sum(r == "gate" for r in self.routes.values()),
            "free_in": free["in"],
            "free_out": free["out"],
        }
        events = sorted(up["events"] + down["events"], key=lambda e: e["step"])
        self.frames.append(
            {
                "tick": tick,
                "works": self.works,
                "closed": self.works and CLOSE <= tick < REOPEN,
                "capacity": self.capacity,
                "credits": credits,
                "free": free,
                "vehicles": vehicles,
                "access_used": up["access_used"],
                "held_at_green": up["held_at_green"],
                "deck_samples": up["deck_samples"],
                "events": events,
                "departures": down["departures"],
                "transfers": [s["id"] for s in up["transfers"]],
                "counts": counts,
                "source_signals": up["junctions"],
                "exit_signals": down["junctions"],
            }
        )

    def at(self, tick):
        return self.frames[max(0, min(self.end, tick))]

    def turns(self):
        stream = TurnStream()
        identity = {
            "schema": SCHEMA,
            "seed": self.seed,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "demo": False,
        }
        stream.consume({**identity, "event": "run_start", "tick": 0, **self.setup})
        for frame in self.frames:
            row = stream.consume(
                {
                    **identity,
                    "event": "roadworks_frame",
                    "tick": frame["tick"],
                    "sample": frame,
                }
            )
            yield json_bytes(row) + b"\n"


class Study:
    def __init__(self, seed=42, capacity=CAPACITY, requests=None):
        self.seed = seed
        self.capacity = capacity
        self.requests = demand(seed) if requests is None else requests
        with Team(1) as one:
            self.arms = {
                case: Trial(one, seed, case, self.requests, capacity) for case in CASES
            }
        self.base, self.works = (self.arms[c] for c in CASES)
        if self.base.unserved != self.works.unserved:
            raise RuntimeError("Changed connectivity")
        self.switched = [
            i for i in self.base.travel if self.base.routes[i] != self.works.routes[i]
        ]
        self.order = list(
            dict.fromkeys(self.works.rerouted + self.switched + list(self.base.by_id))
        )
        self.pressure = max(
            range(CLOSE, REOPEN), key=lambda k: self.works.at(k)["counts"]["blocked"]
        )
        self.holds = sorted({CLOSE, self.pressure, REOPEN, TICKS})

    def summary(self):
        return {
            "seed": self.seed,
            "capacity": self.capacity,
            "checkpoint": TICKS,
            "changed_bridge": len(self.switched),
            "pressure_tick": self.pressure,
            "cases": {case: arm.stats for case, arm in self.arms.items()},
        }


def compare(study, *, evidence=None):
    """Recompute both cases in child processes. Timing never enters turn data."""
    result = {
        "workers": 2,
        "matched": 0,
        "total": sum(arm.end + 1 for arm in study.arms.values()),
        "identical": False,
        "runs": {},
    }
    with Team(2) as team:
        for case, reference in study.arms.items():
            candidate = Trial(team, study.seed, case, study.requests, study.capacity)
            matched = 0
            for tick, (a, b) in enumerate(
                zip_longest(reference.turns(), candidate.turns(), fillvalue=b"")
            ):
                if a != b:
                    folder = (
                        evidence
                        if evidence is not None
                        else default_directory().parent / "roadworks-differences"
                    )
                    result["first_difference"] = {
                        "case": case,
                        **save_mismatch(a, b, tick, root=folder),
                    }
                    return result
                matched += 1
                result["matched"] += 1
            if candidate.stats != reference.stats:
                raise RuntimeError("Equal turns produced different trip measures")
            result["runs"][case] = {
                "matched": matched,
                "handoffs": len(candidate.handoffs),
                "one_ms": reference.execution_ns / 1e6,
                "two_ms": candidate.execution_ns / 1e6,
            }
    result["identical"] = result["matched"] == result["total"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--capacity", type=int, default=CAPACITY, choices=range(1, 73), metavar="1..72"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Repeat with two spawned workers and compare canonical turns",
    )
    args = parser.parse_args()
    s = Study(args.seed, args.capacity)
    output = s.summary()
    if args.check:
        output["replay"] = compare(s)
    sys.stdout.buffer.write(json_bytes(output) + b"\n")
    return 0 if not args.check or output["replay"]["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
