"""Stream a --full-day recording against Python demand and the #0070 paths.

Replay the link queues from lifecycle events. The log omits speeds, so check
stopped counts for consistency without attempting to reproduce the motion.
"""

import argparse
import hashlib
import json
from collections import deque
from pathlib import Path

from coverage_network import Corridor
from day_demand import AADT, DAY, DIRECTIONS, TRUCK_AADT
from native_demand_reference import reference
from sim_identity import json_bytes

SEED = 42
STEPS = 12
MIDNIGHT = DAY * STEPS
FIELDS = ("requested", "active", "offmap", "waiting", "arrived", "unserved")
SETUP = {
    "scenario": "full_day",
    "model": "gateway-day-v1",
    "route_policy": "slot-routes-v1",
    "steps_per_tick": STEPS,
    "day_seconds": DAY,
    "safety_seconds": 2 * DAY,
}

# Direction-local indices in #0070 source/sink order. Each row is one
# nominal deck lane. E3 alternates three mainline trips with one Essex trip.
THROUGH = {
    "west": ((0, 2, 4), (6, 7, 8), tuple(range(9, 17)), (17, 18, 19), (20, 21, 22)),
    "east": ((0,), (1,), (2, 2, 2, 9), (3, 4), (5, 6, 7)),
}


def _route(side: str, slot: int) -> int:
    # One island departure and one arrival per hundred directional requests.
    cycle, lane = divmod(slot, 5)
    if side == "west":
        if slot % 100 == 0:
            return (1, 3, 5)[cycle % 3]
        if slot % 100 == 5:
            return 23
    elif slot % 100 == 4:
        return 8
    elif slot % 100 == 9:
        return (10, 11, 12)[cycle % 3]
    choices = THROUGH[side][lane]
    return choices[cycle % len(choices)]


def _length(key: str) -> int:
    if ".deck." in key:
        return 1_120_000 if key.endswith(".2") else 3_040_000
    if ".ybi." in key:
        return 560_000
    if key.startswith("east.") and ".sf." not in key:
        return 1_028_880
    return 3_086_640


def _compare(record: dict, expected: dict) -> None:
    for key, value in expected.items():
        if json_bytes(record[key]) != json_bytes(value):
            raise ValueError(f"{key} differs from reconstructed ledger")


class _Side:
    def __init__(self, side: str, graph: Corridor, setup: dict):
        self.side = side
        keys = sorted(key for key in graph.links if key.startswith(side + "."))
        links = [
            {"key": k, "id": graph.links[k].id, "length_mm": _length(k)} for k in keys
        ]
        routes = [p for p in graph.paths if p[0] in keys]
        self.paths = [[keys.index(k) for k in p] for p in routes]
        lanes = [int(p[1].split(".")[2][1:]) for p in routes]
        _compare(setup, {"links": links, "paths": self.paths, "lanes": lanes})
        self.route_counts = [0] * len(routes)
        self.pending: list[deque[int]] = [deque() for _ in keys]
        self.moving: list[deque[int]] = [deque() for _ in keys]
        self.leg: dict[int, int] = {}
        self.requested = self.arrived = self.active = 0
        self.travel_steps = self.last_exit = 0
        self.counts: dict[str, int] = {}

    def request(self, slot: int) -> int:
        route = _route(self.side, slot)
        self.route_counts[route] += 1
        self.requested += 1
        self.pending[self.paths[route][0]].append(slot)
        self.leg[slot] = -1
        return route

    def advance(self, elapsed: int, events: list, counts: list) -> None:
        # Every outstanding trip incurs one step, including the step on
        # which it exits. This independently integrates time spent off map.
        self.travel_steps += len(self.leg)
        seen = set()
        if not isinstance(events, list):
            raise TypeError("expected lifecycle events")
        for event in events:
            if not isinstance(event, list) or any(type(n) is not int for n in event):
                raise ValueError("invalid event fields")
            slot = event[1]
            if slot not in self.leg or slot in seen:
                raise ValueError(
                    f"unknown, retired or repeated {self.side} slot {slot}"
                )
            seen.add(slot)
            leg = self.leg[slot]
            path = self.paths[_route(self.side, slot)]
            if leg == -1:
                source = self.pending[path[0]]
                expected = [0, slot]
                self.active += 1
            else:
                source = self.moving[path[leg]]
                expected = (
                    [2, slot] if leg + 1 == len(path) else [1, slot, path[leg + 1]]
                )
            if event != expected or not source or source.popleft() != slot:
                raise ValueError(
                    f"wrong event or queue order for {self.side} slot {slot}"
                )
            if leg + 1 == len(path):
                self.active -= 1
                self.arrived += 1
                self.last_exit = elapsed
                del self.leg[slot]
            else:
                self.leg[slot] = leg + 1
                self.moving[path[leg + 1]].append(slot)

        offmap = len(self.leg) - self.active
        waiting = counts[3]
        expected = [self.requested, self.active, offmap, waiting, self.arrived, 0]
        if (
            counts != expected
            or any(type(n) is not int for n in counts)
            or not offmap <= waiting <= len(self.leg)
            or self.requested != len(self.leg) + self.arrived
        ):
            raise ValueError(f"inconsistent {self.side} counts")
        self.counts = dict(zip(FIELDS, expected, strict=True), unfinished=len(self.leg))

    def check_links(self, rows: list) -> None:
        total = 0
        for queue, (active, stopped) in zip(self.moving, rows, strict=True):
            if (
                type(active) is not int
                or type(stopped) is not int
                or active != len(queue)
                or not 0 <= stopped <= active
            ):
                raise ValueError(f"inconsistent {self.side} link counts")
            total += stopped
        if total + self.counts["offmap"] != self.counts["waiting"]:
            raise ValueError(f"inconsistent {self.side} stopped total")


def _snapshot(view: dict, sides: dict[str, _Side], elapsed: int, trucks: int) -> None:
    _compare(
        view,
        {
            "elapsed": elapsed,
            "counts": [r.counts for r in sides.values()],
            "cars": sum(r.requested for r in sides.values()) - trucks,
            "trucks": trucks,
        },
    )
    for road, rows in zip(sides.values(), view["link_counts"], strict=True):
        road.check_links(rows)


def check(root: Path | str) -> None:
    """Reconcile through the exact final exit. Report the first bad step."""
    root = Path(root)
    digest = hashlib.sha256()
    size = step = trucks = peak = peak_elapsed = 0
    requests = (json.loads(line) for line in reference(SEED))
    sides: dict[str, _Side] = {}
    try:
        summary = json.loads((root / "summary.json").read_bytes())
        _compare(summary, {"schema": "citiesspire.full-day.v1", "passed": True})
        peak_at = summary["peak_elapsed"]
        request = next(requests, None)
        with (root / "day.jsonl").open("rb") as stream:
            while True:
                raw = stream.readline()
                if not raw:
                    raise ValueError("recording ended before clearance")
                frame = json.loads(raw)
                digest.update(raw)
                size += len(raw)
                sample = frame["state"]["sample"]
                second, sub = divmod(step, STEPS)
                clock = (
                    frame["tick"],
                    frame["substep"],
                    sample["second"],
                    frame["seed"],
                )
                if (
                    clock != (step, sub, second, SEED)
                    or any(type(n) is not int for n in clock)
                    or frame["schema"] != "citiesspire.turn.v2"
                    or frame["scenario"] != "full_day"
                    or frame["event"] != "day_frame"
                    or ("setup" in frame) != (step == 0)
                    or raw != json_bytes(frame) + b"\n"
                ):
                    raise ValueError("wrong clock, header or canonical encoding")
                if step == 0:
                    _compare(frame["setup"], SETUP)
                    graph = Corridor(SEED)
                    networks = frame["setup"]["networks"]
                    for side, net in zip(DIRECTIONS, networks, strict=True):
                        sides[side] = _Side(side, graph, net)

                births = []
                while sub == 0 and request is not None and request["second"] == second:
                    request["route"] = sides[request["direction"]].request(
                        request["slot"]
                    )
                    trucks += request["class"] == "truck"
                    births.append(request)
                    request = next(requests, None)
                if sample["births"] != births or (
                    births and json_bytes(sample["births"]) != json_bytes(births)
                ):
                    raise ValueError("births or routes differ from Python demand")
                elapsed = step + 1
                for road, events, counts in zip(
                    sides.values(), sample["events"], sample["counts"], strict=True
                ):
                    road.advance(elapsed, events, counts)
                active = sum(r.active for r in sides.values())
                if active > peak:
                    peak, peak_elapsed = active, elapsed
                done = elapsed >= MIDNIGHT and all(not r.leg for r in sides.values())
                if elapsed == peak_at:
                    _snapshot(summary["peak"], sides, elapsed, trucks)
                if "view" in sample:
                    _snapshot(sample["view"], sides, elapsed, trucks)
                if elapsed == MIDNIGHT:
                    _compare(summary, {"midnight": sample["view"]})
                    if (
                        request is not None
                        or trucks != TRUCK_AADT
                        or sum(r.requested for r in sides.values()) != AADT
                    ):
                        raise ValueError("incomplete workday demand")
                if done:
                    _compare(summary, {"final": sample["view"], "peak": sample["peak"]})
                    break
                step += 1
            if stream.read(1):
                step += 1
                raise ValueError("extra movement after final exit")
        routes = [r.route_counts for r in sides.values()]
        if sum(sum(n > 0 for n in side) for side in routes) != 37:
            raise ValueError("missing gateway paths")
        last = [r.last_exit for r in sides.values()]
        if max(last) != elapsed:
            raise ValueError("last movement did not clear a trip")
        _compare(
            summary,
            {
                "cleared": True,
                "cutoff": False,
                "steps": elapsed,
                "clearance_steps": elapsed - MIDNIGHT,
                "last_exit_elapsed": last,
                "arrived_travel_steps": [r.travel_steps for r in sides.values()],
                "route_counts": routes,
                "peak_active": peak,
                "peak_elapsed": peak_elapsed,
            },
        )
        _compare(
            summary["receipt"],
            {"matched": elapsed, "bytes": size, "sha256": digest.hexdigest()},
        )
    except (OSError, KeyError, TypeError, IndexError, ValueError) as exc:
        raise ValueError(f"Full day at step {step}: {exc}") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        check(parser.parse_args().directory)
    except ValueError as error:
        parser.error(str(error))
    print("All 231,000 requests and 37 routes reconciled through the final exit.")
