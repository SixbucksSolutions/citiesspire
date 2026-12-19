"""Matched bridge experiments. Keep fixed-window service separate from trip time."""

import argparse
import math
import sys
from collections import Counter

from crossing_flow import STEPS, TICKS, run
from sim_identity import json_bytes

CASES = ("base", "wide", "gate")
NAMES = {"base": "Bay baseline", "wide": "Widen Bay", "gate": "Add Golden Gate"}
ROUTES = ("bay", "gate")
DIRECTIONS = ("out", "in")


def _point(frame):
    """Sample instantaneous stopped vehicles, counting each body once."""
    q = Counter()
    for v in frame["vehicles"]:
        route = v["route"]
        if v["stage"] == "waiting":
            q[route + "_queue"] += 1
        elif v["stage"] == "downstream" and v["stopped"]:
            q[route + "_after"] += 1
        elif v["stage"] == "approach" and v["stopped"]:
            q["feeder"] += 1
    return {
        "tick": frame["tick"],
        "feeder": q["feeder"],
        "entry": q["bay_queue"] + q["gate_queue"],
        "after": q["bay_after"] + q["gate_after"],
        "bay_queue": q["bay_queue"],
        "gate_queue": q["gate_queue"],
        "bay_after": q["bay_after"],
        "gate_after": q["gate_after"],
    }


def _travel(steps):
    if not steps:
        return {"mean": None, "p95": None, "slowest": None}
    times = sorted(steps)
    return {
        "mean": sum(times) / (len(times) * STEPS),
        "p95": times[math.ceil(0.95 * len(times)) - 1] / STEPS,
        "slowest": times[-1] / STEPS,
    }


class Measurement:
    def __init__(self, case, result):
        self.case = case
        self.result = result
        self.by_id = {t["id"]: t for t in result.requests}
        self.end = len(result.frames) - 1
        if self.end < TICKS or len(self.by_id) != len(result.requests):
            raise ValueError("Missing observation window or duplicate request")
        self.departures = {}
        self.routes = {}
        self.forecasts = {}
        self.trend = []
        unserved = set(result.unserved)
        if not unserved <= self.by_id.keys() or len(unserved) != len(result.unserved):
            raise ValueError("Unknown or duplicate unserved request")
        for tick, frame in enumerate(result.frames):
            if frame["tick"] != tick:
                raise ValueError("Missing or unordered crossing tick")
            for event in frame["events"]:
                if event["event"] == "route chosen":
                    self.forecasts[event["id"]] = (
                        event["estimated_ticks_to_downstream"]
                        if "estimated_ticks_to_downstream" in event
                        else event["estimated_ticks_to_far_shore"]
                    )
            for d in frame["departures"]:
                identity = d["id"]
                if (
                    identity not in self.by_id
                    or identity in self.departures
                    or identity in unserved
                ):
                    raise ValueError("Invalid trip completion")
                if not (tick - 1) * STEPS < d["exit_step"] <= tick * STEPS:
                    raise ValueError("Exit outside reporting tick")
                self.departures[identity] = d
            visible = set()
            for v in frame["vehicles"]:
                if v["id"] in visible:
                    raise ValueError("Duplicate vehicle")
                visible.add(v["id"])
            due = {
                identity for identity, t in self.by_id.items() if t["arrival"] <= tick
            }
            if visible != due - unserved - self.departures.keys():
                raise ValueError("Inconsistent crossing inventory")
            for v in (*frame["vehicles"], *frame["departures"]):
                identity = v["id"]
                if v["direction"] != self.by_id[identity]["direction"]:
                    raise ValueError("Trip changed direction")
                route = v["route"]
                if route is not None and (
                    route not in result.layout["lanes_per_direction"]
                    or self.routes.setdefault(identity, route) != route
                ):
                    raise ValueError("Unreachable or inconsistent crossing")
            point = _point(frame)
            point.update(
                completed=len(self.departures),
                unfinished=len(self.by_id) - len(unserved) - len(self.departures),
                unserved=len(unserved),
            )
            self.trend.append(point)
        self.travel = {
            i: d["exit_step"] - round(self.by_id[i]["arrival"] * STEPS)
            for i, d in self.departures.items()
        }
        if any(s < 0 for s in self.travel.values()):
            raise ValueError("Trip finished before its request")
        self.stats = self._report()

    def peak(self, metric):
        return max(self.trend[: TICKS + 1], key=lambda f: f[metric])

    def _report(self):
        checkpoint = self.trend[TICKS]
        split = Counter(
            (route, self.by_id[i]["direction"]) for i, route in self.routes.items()
        )
        assigned = len(self.routes)
        crossings = {}
        for route in ROUTES:
            n = sum(split[route, d] for d in DIRECTIONS)
            crossings[route] = {
                "assigned": n,
                "share": n / assigned if assigned else None,
                "out": split[route, "out"],
                "in": split[route, "in"],
                "entry_peak": self.peak(route + "_queue")[route + "_queue"],
                "after_peak": self.peak(route + "_after")[route + "_after"],
                "exited_at_checkpoint": sum(
                    v["route"] == route and v["exit_step"] <= TICKS * STEPS
                    for v in self.departures.values()
                ),
                **_travel(
                    [s for i, s in self.travel.items() if self.routes[i] == route]
                ),
            }
        return {
            "requested": len(self.by_id),
            "routes": crossings,
            "unassigned": len(self.by_id) - assigned - len(self.result.unserved),
            "checkpoint": TICKS,
            "completed": checkpoint["completed"],
            "unfinished": checkpoint["unfinished"],
            "unserved": checkpoint["unserved"],
            "exits_per_tick": checkpoint["completed"] / TICKS,
            "entry_peak": self.peak("entry")["entry"],
            "after_peak": self.peak("after")["after"],
            "feeder_peak": self.peak("feeder")["feeder"],
            "last_exit": max(
                (d["exit_step"] / STEPS for d in self.departures.values()), default=None
            ),
            "final_completed": len(self.departures),
            "final_unfinished": self.trend[-1]["unfinished"],
            **_travel(list(self.travel.values())),
        }


class Experiment:
    def __init__(self, seed=42, *, runner=run):
        self.seed = seed
        self.arms = {}
        for case in CASES:
            result = runner(seed, case)
            if not self.arms:
                self.requests = result.requests
                self.timing = result.layout["signal_plan"]
            elif (
                json_bytes(result.requests) != json_bytes(self.requests)
                or result.layout["signal_plan"] != self.timing
            ):
                raise ValueError("Demand or signal timing changed between layouts")
            self.arms[case] = Measurement(case, result)
        ids = [trip["id"] for trip in self.requests]
        self.common = [i for i in ids if all(i in m.travel for m in self.arms.values())]
        self.detours = [i for i in ids if self.arms["gate"].routes.get(i) == "gate"]
        self.order = self.detours + [i for i in ids if i not in self.detours]
        reference = self.arms["base"]
        for m in self.arms.values():
            diff = [reference.travel[i] - m.travel[i] for i in self.common]
            paired_times = _travel([m.travel[i] for i in self.common])
            m.stats.update(
                paired=len(diff),
                faster=sum(x > 0 for x in diff),
                slower=sum(x < 0 for x in diff),
                net_saved=sum(diff) / STEPS,
                matched_mean=paired_times["mean"],
                matched_p95=paired_times["p95"],
            )

    def summary(self):
        return {
            "seed": self.seed,
            "steps_per_tick": STEPS,
            "checkpoint": TICKS,
            "cases": {k: m.stats for k, m in self.arms.items()},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Replay every case and compare all committed tick records",
    )
    args = parser.parse_args()
    exp = Experiment(args.seed)
    report = exp.summary()
    if args.check:
        from scaling_study import save_mismatch

        checked = 0
        for case, arm in exp.arms.items():
            repeat = run(args.seed, case)
            if (repeat.layout, repeat.requests, repeat.unserved) != (
                arm.result.layout,
                arm.result.requests,
                arm.result.unserved,
            ):
                raise RuntimeError(f"Replay setup changed for {case}")
            for tick in range(max(len(repeat.frames), arm.end + 1)):
                a, b = (
                    json_bytes(r.frames[tick]) + b"\n" if tick < len(r.frames) else b""
                    for r in (arm.result, repeat)
                )
                if a != b:
                    report["difference"] = {"case": case, **save_mismatch(a, b, tick)}
                    sys.stdout.buffer.write(json_bytes(report) + b"\n")
                    return 1
                checked += 1
        report["matched_records"] = checked
    sys.stdout.buffer.write(json_bytes(report) + b"\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
