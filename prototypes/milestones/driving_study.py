"""Auditable driving comparisons. Only CitiesSpire runs are timed.

The two isolated cases share motion inputs. Junction cases reuse the accepted
lane simulator. See ../../docs/driving-comparison.md for sources and limits.
"""

import argparse
import json
from dataclasses import dataclass
from itertools import pairwise
from math import atan2, degrees, hypot
from statistics import median
from time import perf_counter_ns

import first_flow
import incident
import junction
import lane_flow
import motion_cases as motion
from first_network import example
from lane_controls import Rules, change_path
from lane_study import Scenario, pose

CASES = {
    "merge": ("Zipper merge", "Quarter step", "Distance rule"),
    "brake": ("Brake mid-change", "Quarter step", "Distance rule"),
    "exit": ("Full exit", "Exit open", "Exit blocked"),
    "turn": ("Late turn", "Through only", "Turn permitted"),
}
HUB = example(True).hub
assert HUB is not None


def scenario(case, alternative):
    if case == "exit":
        return Scenario(blocked=alternative)
    if case == "turn":
        rules = Rules()
        if alternative:
            rules = rules.connect("to_i280", 1, 1)
        return Scenario(rules, late=True)
    raise ValueError("Unknown junction scenario")


def _run(case, seed, alternative):
    if case in motion.HORIZONS:
        return motion.simulate(case, seed, distance=alternative)
    return scenario(case, alternative).run(seed, HUB)


def _street_frame(rules, original, step):
    """Compare along-lane gaps on shared approaches and exits only.

    A changing body reserves two lanes. Progress on an approach is measured
    from the stop line, including the extra length of a curve. No through-box
    gap is inferred from screen distance between unrelated lanes.
    """
    cars = []
    lanes = {}
    for body in original["vehicles"]:
        key = body["route"]
        src = body["in_lane"]
        start, box, _ = rules.paths(key, src, HUB)
        if "change_from" in body:
            start = change_path(HUB, body["change_from"], src)
        rear, front = pose(rules, HUB, body)
        dx, dy = front[0] - rear[0], front[1] - rear[1]
        s = body["front"] - start.length
        r = body["rear"] - start.length
        held = []
        if r <= 0:
            for n in body["occupied_lanes"]:
                lanes.setdefault(("in", body["origin"], n), []).append((s, r))
                held.append([body["origin"], n])
        if s >= box.length or body["reserved"]:
            n = body["out_lane"]
            held.append([body["destination"], n])
            if s >= box.length:
                lanes.setdefault(("out", body["destination"], n), []).append(
                    (s - box.length, r - box.length)
                )
        cars.append(
            {
                "slot": body["slot"],
                "id": body["id"],
                "kind": body["kind"],
                "x": (front[0] + rear[0]) / 2,
                "y": (front[1] + rear[1]) / 2,
                "angle": degrees(atan2(dy, dx)),
                "length": hypot(dx, dy),
                "width": 5.4,
                "speed": body["speed"] / first_flow.STEPS,
                "route": key,
                "in_lane": src,
                "out_lane": body["out_lane"],
                "lanes": held,
                "reserved": body["reserved"],
                "front": body["front"],
                "rear": body["rear"],
            }
        )
    gaps = [
        leader[1] - follower[0]
        for row in lanes.values()
        for follower, leader in pairwise(sorted(row))
    ]
    return {
        "step": step,
        "vehicles": cars,
        "gap": min(gaps, default=None),
        **{
            k: original[k]
            for k in (
                "blocked",
                "one_space",
                "events",
                "owner",
                "missed",
                "completed",
                "successful",
                "unfinished",
                "unserved",
                "waiting",
                "queued",
                "spillback",
                "yields",
                "stops",
            )
        },
    }


def _measure(frames, street):
    """Add per-step deltas and cumulative extrema without changing raw replays."""
    previous = {}
    highest = drift = violations = peak = 0
    minimum = None
    for f in frames:
        delta = {}
        for car in f["vehicles"]:
            old = previous.get(car["id"])
            travel = 0.0
            if old:
                # A street vehicle's front travels arc length along its path.
                travel = (
                    car["front"] - old["front"]
                    if street
                    else hypot(car["x"] - old["x"], car["y"] - old["y"])
                )
                if not street and car["speed"] == 0:
                    drift += abs(car["y"] - old["y"])
                if travel > car["speed"] + 1e-8:
                    violations += 1
                highest = max(highest, travel)
            car["travel"] = travel
            delta[car["id"]] = car
        previous = delta
        peak = max(peak, f["queued"])
        if f["gap"] is not None and (minimum is None or f["gap"] < minimum):
            minimum = f["gap"]
        f.update(
            min_gap=minimum,
            max_step=highest,
            stopped_slide=drift,
            over_budget=violations,
            peak=peak,
        )


def _focus(frame, slot):
    return next((v for v in frame["vehicles"] if v["slot"] == slot), None)


@dataclass
class Replay:
    label: str
    frames: list
    timing_ms: list
    mismatch: int | None
    settings: dict

    def summary(self, index=-1):
        frame = self.frames[index]
        fields = (
            "min_gap",
            "max_step",
            "stopped_slide",
            "over_budget",
            "peak",
            "queued",
            "completed",
            "successful",
            "unfinished",
            "unserved",
            "waiting",
            "missed",
            "spillback",
            "yields",
            "stops",
        )
        return {
            "label": self.label,
            "settings": self.settings,
            "matched": self.mismatch is None,
            "first_difference": self.mismatch,
            "full_run_ms": self.timing_ms,
            "median_ms": median(self.timing_ms),
            **{k: frame[k] for k in fields if k in frame},
        }


@dataclass
class Comparison:
    case: str
    seed: int
    demand: list
    left: Replay
    right: Replay

    @property
    def steps(self):
        return len(self.left.frames) - 1

    @property
    def focus(self):
        return motion.TARGET if self.case in motion.HORIZONS else 3

    def summary(self, index=-1):
        return {
            "case": self.case,
            "seed": self.seed,
            "steps": self.steps,
            "requests": len(self.demand),
            "left": self.left.summary(index),
            "right": self.right.summary(index),
        }

    def holds(self):
        if self.case == "merge":
            both = next(
                f["step"]
                for f in self.right.frames
                if (target := _focus(f, self.focus))
                and len(target["occupied_lanes"]) == 2
            )
            return {1: "grant", both: "both"}
        if self.case == "brake":
            return {motion.STOP_STEP + 1: "stopped", motion.RESUME_STEP: "resume"}
        if self.case == "exit":
            return {
                (first_flow.RELEASE_TICK - 1) * first_flow.STEPS: "full",
                (first_flow.OPEN_TICK - 1) * first_flow.STEPS: "pocket",
            }
        missed = next(f["step"] for f in self.left.frames if f["missed"])
        crossing = next(f["step"] for f in self.right.frames if f["owner"] == 3)
        return {missed: "miss", crossing + 3: "turn"}


def compare(case, seed=42, repeats=3):
    """Compare every raw snapshot with repeated runs before deriving metrics."""
    if case not in CASES or repeats < 2:
        raise ValueError("Select a known case and at least two runs")
    raw: list[list] = [[], []]
    timings = [[], []]
    errors: list[int | None] = [None, None]
    for repetition in range(repeats):
        for i in (1, 0) if repetition % 2 else (0, 1):
            t0 = perf_counter_ns()
            result = _run(case, seed, bool(i))
            timings[i].append((perf_counter_ns() - t0) / 1e6)
            if repetition == 0:
                raw[i] = result
            elif result != raw[i] and errors[i] is None:
                errors[i] = next(
                    (
                        j
                        for j, (a, b) in enumerate(zip(raw[i], result, strict=False))
                        if a != b
                    ),
                    min(len(result), len(raw[i])),
                )
            del result
    if len(raw[0]) != len(raw[1]):
        raise ValueError("Mismatched comparison horizon")
    street = case not in motion.HORIZONS
    if street:
        demand = lane_flow.demand(seed)
    else:
        demand = raw[0][0]["vehicles"]
        if demand != raw[1][0]["vehicles"]:
            raise ValueError("Mismatched initial state")
        demand = [dict(v) for v in demand]
    runs = []
    for i, frames in enumerate(raw):
        if street:
            setup = scenario(case, bool(i))
            normalized = [
                _street_frame(setup.rules, f, j) for j, f in enumerate(frames)
            ]
            settings = {"hub": HUB, **setup.snapshot()}
        else:
            normalized = frames
            settings = {"distance": bool(i), "lane_width": motion.LANE_WIDTH}
        _measure(normalized, street)
        runs.append(
            Replay(CASES[case][i + 1], normalized, timings[i], errors[i], settings)
        )
    return Comparison(case, seed, demand, *runs)


def originals(seed):
    """Sanity checks against the actual old demos. Their horizons are different."""
    city = incident.make_city(seed)
    flow = incident.IncidentFlow()
    stopped = 0
    prev = {}
    for tick in range(60):
        if tick in (12, 36):
            flow.set_blocked(tick == 12)
        city.step(lambda work, items: work(items), flow=flow)
        for frame in flow.frames[1:]:
            for identity, (_, body) in frame.bodies.items():
                assert isinstance(body, incident.LaneBody)
                old = prev.get(identity)
                if old and old.front == body.front and old.lateral != body.lateral:
                    stopped += 1
                prev[identity] = body
    frames = junction.simulate(seed)
    track = [v for f in frames for v in f["vehicles"] if v["slot"] == 0]
    displacements = [
        hypot(a["x"] - b["x"], a["y"] - b["y"]) for a, b in pairwise(track)
    ]
    return {
        "incident_0004": {
            "ticks": 60,
            "merges": flow.merges,
            "zero_forward_lateral_steps": stopped,
        },
        "junction_0007": {
            "ticks": junction.TICKS,
            "max_step": max(displacements),
            "over_budget": sum(
                d > b["speed"] / junction.STEPS + 1e-8
                for d, b in zip(displacements, track[1:], strict=True)
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 2:
        parser.error("--runs must be at least 2")
    results = {key: compare(key, args.seed, args.runs).summary() for key in CASES}
    print(
        json.dumps(
            {
                "measured": "CitiesSpire only",
                "originals": originals(args.seed),
                "comparisons": results,
            }
        )
    )
    return int(
        any(
            not row[side]["matched"]
            for row in results.values()
            for side in ("left", "right")
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
