"""Audit --follow-day against an unobserved --full-day baseline.

Replay queue membership, not the driver's speed choice. The day records no
other vehicle's pose, so braking room is checked against the recorded limit.
"""

import argparse
import hashlib
import json
from contextlib import ExitStack
from itertools import pairwise
from pathlib import Path
from typing import BinaryIO

from coverage_network import Corridor
from day_demand import DIRECTION_AADT, DIRECTIONS, demand
from native_day_reference import (
    MIDNIGHT,
    SEED,
    SETUP,
    STEPS,
    _compare,
    _route,
    _Side,
    _snapshot,
)
from native_day_study import read_report
from native_demand_reference import _encode
from native_peak_study import integer, require
from native_trip_timing import TripTiming
from sim_identity import json_bytes

BRAKE = 38  # mm per movement squared
GAP = 2000  # mm reserved beyond the limiting leader's rear
# Accepted #0080 bytes, also checked by test_native_day and the 2D client.
DAY_SHA256 = "bd61a9ac50bcef3e3c73450a73ed8797ecf63c6c0589632c2ab1cb56ebe9c851"
KEYS = {
    "tick",
    "slot",
    "event",
    "before",
    "after",
    "reason",
    "following",
    "leader_slot",
    "limit_mm",
}


def _pose(p, path, top):
    require(
        isinstance(p, list)
        and len(p) == 4
        and all(integer(x) for x in p)
        and p[0] < len(path)
        and p[1] == path[p[0]]
        and p[3] <= top,
        "Invalid route position or speed",
    )
    return p


class _Trip:
    def __init__(self, road: _Side, net, receipt, stream: BinaryIO):
        self.road = road
        self.stream = stream
        self.receipt = receipt
        self.digest = hashlib.sha256()
        self.size = 0
        side, self.slot = road.side, receipt["slot"]
        require(
            integer(self.slot, 0, DIRECTION_AADT[side] - 1), "Invalid selected slot"
        )
        request = demand(SEED, side)[self.slot]
        route = _route(side, self.slot)
        self.birth = dict(json.loads(_encode(SEED, side, request)), route=route)
        _compare(receipt, {"birth": self.birth})
        self.start = request.second * STEPS
        self.path = road.paths[route]
        self.links = net["links"]
        self.inlets = [set() for _ in self.links]
        for path in road.paths:
            for a, b in pairwise(path):
                self.inlets[b].add(a)
        self.length, self.top, self.accel = (
            (12000, 1250, 10) if request.truck else (4500, 1429, 18)
        )
        self.pose = self.admit = self.exit = None
        self.first_brake = self.closest = None
        self.stopped = self.braking = self.maximum = self.leaders = self.transfers = 0

    def _leader(self, events):
        # Before movement a transfer still constrains the following body.
        # An exiting vehicle is removed before its successor moves.
        queue = self.road.moving[self.pose[1] if self.pose else self.path[0]]
        pos = queue.index(self.slot) if self.pose else len(queue)
        return queue[pos - 1] if pos and [2, queue[pos - 1]] not in events else None

    def _constraint(self, row, leader, leg, end):
        reason, other, limit = row["reason"], row["leader_slot"], row["limit_mm"]
        following = False
        terminal = leg + 1 == len(self.path)
        if other is not None:
            require(
                integer(other) and other in self.road.leg and other != self.slot,
                "Invalid leader slot",
            )
            self.leaders += 1
        if leader is not None:
            following = True
            require(
                reason == "leader"
                and other == leader
                and integer(limit, 0, end - GAP - 1),
                "Wrong same-lane leader or limit",
            )
        elif terminal:
            require(
                other is None
                and (
                    (
                        reason == "terminal"
                        and integer(limit)
                        and limit == end + self.length - 1
                    )
                    or (reason == "reserved" and limit is None)
                ),
                "Invalid terminal constraint",
            )
        else:
            target = self.path[leg + 1]
            tail = self.road.moving[target]
            # Downstream lanes have already moved. Omit our own new position.
            n = len(tail) - (row["event"] == "transfer")
            receiver = tail[n - 1] if n else None
            if reason == "receiver":
                maximum = end + self.links[target]["length_mm"]
                following = len(self.inlets[target]) == 1 and receiver is not None
                require(
                    other == receiver
                    and integer(limit, end - 1, maximum)
                    and (
                        limit < maximum - GAP if other is not None else limit == maximum
                    ),
                    "Wrong receiving queue or limit",
                )
            elif reason == "crossing":
                require(
                    other is not None
                    and self.road.leg[other] > 0
                    and self.road.paths[_route(self.road.side, other)][
                        self.road.leg[other] - 1
                    ]
                    == self.path[leg]
                    and integer(limit, end - 12000 - GAP, end - 1),
                    "Wrong crossing rear",
                )
                # A split can constrain the other branch with or without a grant.
                following = row["following"]
                require(
                    not following
                    or (len(self.inlets[target]) == 1 and receiver is not None),
                    "Invalid crossing continuation",
                )
            else:
                require(
                    reason == "seam"
                    and other is None
                    and integer(limit)
                    and limit == end - 1,
                    "Invalid seam constraint",
                )
        require(row["following"] is following, "Wrong following state")

    def _movement(self, row, leader):
        leg, link, front, old = _pose(row["before"], self.path, self.top)
        end = self.links[link]["length_mm"]
        if row["event"] == "admit":
            require(leg == 0 and front == self.length, "Wrong initial position")
            self.admit = row["tick"]
        else:
            require(self.pose == row["before"], "Discontinuous trip")
        if row["event"] == "exit":
            require(
                leg + 1 == len(self.path)
                and 1 <= end + self.length - front <= max(old, 1)
                and (old == self.top or end + self.length - front == 1),
                "Premature exit",
            )
            self.exit = row["tick"]
            return
        self._constraint(row, leader, leg, end)
        self.pose = _pose(row["after"], self.path, self.top)
        new_leg, _, new, speed = self.pose
        transfer = row["event"] == "transfer"
        self.transfers += transfer
        require(
            new_leg == leg + transfer
            and new + end * transfer == front + speed
            and (new < end or (leg + 1 == len(self.path) and new < end + self.length)),
            "Distance or transfer differs",
        )
        require(-BRAKE <= speed - old <= self.accel, "Invalid braking or acceleration")
        limit = row["limit_mm"]
        if limit is None:
            require(
                old == speed == self.top
                and speed < end + self.length - front <= sum(range(speed, 0, -BRAKE)),
                "Invalid reserved exit approach",
            )
        else:
            # Sum exact discrete stopping moves against a stationary obstacle.
            require(
                sum(range(speed, 0, -BRAKE)) <= limit - front,
                "Insufficient braking room",
            )
            if row["reason"] == "leader":
                gap = limit + GAP - front - speed
                if self.closest is None or gap < self.closest[0]:
                    self.closest = (gap, row["tick"], row["leader_slot"])
        self.stopped += speed == 0
        if speed < old:
            self.braking += 1
            self.maximum = max(self.maximum, old - speed)
            if self.first_brake is None:
                self.first_brake = (row["tick"], old, speed, row["reason"])

    def advance(self, tick, events, counts):
        if tick < self.start or self.exit is not None:
            self.road.advance(tick + 1, events, counts)
            return
        leader = self._leader(events)
        self.road.advance(tick + 1, events, counts)
        raw = self.stream.readline(2049)
        require(
            len(raw) <= 2048 and raw.endswith(b"\n"), "Missing or oversized movement"
        )
        self.digest.update(raw)
        self.size += len(raw)
        row = json.loads(raw)
        require(
            isinstance(row, dict)
            and row.keys() == KEYS
            and json_bytes(row) + b"\n" == raw
            and integer(row["tick"])
            and row["tick"] == tick
            and integer(row["slot"])
            and row["slot"] == self.slot
            and type(row["following"]) is bool,
            "Invalid tagged movement",
        )
        event = "wait" if self.admit is None else "move"
        for change in events:
            if change[1] == self.slot:
                event = ("admit", "transfer", "exit")[change[0]]
        require(row["event"] == event, "Trip event differs from day")
        if event in ("wait", "exit"):
            require(
                row["reason"] == ("offmap" if event == "wait" else "exit")
                and row["after"] is row["leader_slot"] is row["limit_mm"] is None
                and not row["following"],
                "Invalid inactive state",
            )
        if event == "wait":
            require(row["before"] is None, "Off-map vehicle has a pose")
        else:
            self._movement(row, leader)

    def result(self):
        if self.exit is None or self.admit is None or self.stream.read(1):
            raise ValueError("Missing exit or extra trip movement")
        travel = self.exit - self.start + 1
        digest = self.digest.hexdigest()
        _compare(
            self.receipt, {"matched": travel, "bytes": self.size, "sha256": digest}
        )
        b = self.birth
        return {
            "direction": self.road.side,
            "slot": self.slot,
            "vehicle": b["vehicle"]["id"],
            "driver": b["driver"]["id"],
            "class": b["class"],
            "route": b["route"],
            "path": [self.links[i]["key"] for i in self.path],
            "request_tick": self.start,
            "admit_tick": self.admit,
            "exit_tick": self.exit,
            "travel_steps": travel,
            "offmap_steps": self.admit - self.start,
            "stopped_steps": self.stopped,
            "brake_steps": self.braking,
            "max_brake_mm": self.maximum,
            "leader_steps": self.leaders,
            "transfers": self.transfers,
            "sha256": digest,
        }


class _DayDifference(ValueError):
    """Byte comparison already identifies the exact first differing record."""


def _records(case: BinaryIO, baseline: BinaryIO, steps):
    for tick in range(steps):
        raw = case.readline(262145)
        expected = baseline.readline(262145)
        if raw != expected:
            raise _DayDifference(f"First day difference at tick {tick}")
        if len(raw) > 262144 or not raw.endswith(b"\n"):
            raise _DayDifference(f"Invalid day line at tick {tick}")
        yield tick, raw
    if case.read(1) or baseline.read(1):
        raise _DayDifference(f"Extra record at tick {steps}")


def _replay(case, baseline, report, stack):
    observed = stack.enter_context((case / "day.jsonl").open("rb"))
    original = stack.enter_context((baseline / "day.jsonl").open("rb"))
    follow = report["follow"]
    _compare(follow, {"schema": "citiesspire.follow-day.v1"})
    digest = hashlib.sha256()
    size = poses = peak = peak_at = waiting = offmap = 0
    trucks = [0, 0]
    sides: dict[str, _Side] = {}
    trips: dict[str, _Trip] = {}
    steps = report["steps"]
    tick = 0
    try:
        for tick, raw in _records(observed, original, steps):
            digest.update(raw)
            size += len(raw)
            frame = json.loads(raw)
            if not tick:
                setup = frame["setup"]
                _compare(setup, SETUP)
                graph = Corridor(SEED)
                for side, net in zip(DIRECTIONS, setup["networks"], strict=True):
                    road = sides[side] = _Side(side, graph, net)
                    stream = stack.enter_context((case / f"{side}.jsonl").open("rb"))
                    trips[side] = _Trip(road, net, follow[side], stream)
            sample = frame["state"]["sample"]
            require(
                frame["tick"] == tick
                and frame["substep"] == tick % STEPS
                and sample["second"] == tick // STEPS,
                "Wrong workday clock",
            )
            for b in sample["births"]:
                side = b["direction"]
                road, trip = sides[side], trips[side]
                require(
                    b["slot"] == road.requested
                    and b["route"] == road.request(b["slot"]),
                    "Wrong slot or route",
                )
                trucks[side == "east"] += b["class"] == "truck"
                if b["slot"] == trip.slot:
                    require(
                        tick == trip.start and json_bytes(b) == json_bytes(trip.birth),
                        "Tagged birth differs from demand",
                    )
            counts = sample["counts"]
            for i, trip in enumerate(trips.values()):
                trip.advance(tick, sample["events"][i], counts[i])
            elapsed = tick + 1
            active = counts[0][1] + counts[1][1]
            poses += active
            if active > peak:
                peak, peak_at = active, elapsed
            waiting = max(waiting, counts[0][3] + counts[1][3])
            offmap = max(offmap, counts[0][2] + counts[1][2])
            if elapsed == report["peak_elapsed"]:
                _snapshot(report["peak"], sides, elapsed, sum(trucks))
            if elapsed == MIDNIGHT or elapsed == steps:
                _snapshot(sample["view"], sides, elapsed, sum(trucks))
                _compare(
                    report,
                    {"midnight" if elapsed == MIDNIGHT else "final": sample["view"]},
                )
            if elapsed == steps:
                _compare(report, {"peak": sample["peak"]})
        require(digest.hexdigest() == DAY_SHA256, "Day differs from #0080")
        _compare(
            report["receipt"],
            {
                "matched": steps,
                "bytes": size,
                "sha256": digest.hexdigest(),
                "pose_checks": poses,
            },
        )
        _compare(
            report,
            {
                "peak_active": peak,
                "peak_elapsed": peak_at,
                "peak_waiting": waiting,
                "peak_offmap": offmap,
                "trucks_arrived": trucks,
                "route_counts": [s.route_counts for s in sides.values()],
                "arrived_travel_steps": [s.travel_steps for s in sides.values()],
                "last_exit_elapsed": [s.last_exit for s in sides.values()],
                "transfers": [
                    sum(
                        (len(p) - 1) * n
                        for p, n in zip(s.paths, s.route_counts, strict=True)
                    )
                    for s in sides.values()
                ],
            },
        )
        return trips
    except _DayDifference:
        raise
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as error:
        raise ValueError(f"Workday tick {tick}: {error}") from error


def _audit(case: Path, baseline: Path):
    try:
        report, original = read_report(case), read_report(baseline)
        require(
            report["passed"] and "follow" not in original,
            "Need cleared case and plain baseline",
        )
        # Host measurements and recording queue watermarks vary across runs.
        omit = {"follow", "receipt", "run_ns", "loop_ns", "metrics", "os", "arch"}
        with ExitStack() as stack:
            trips = _replay(case, baseline, report, stack)
            _compare(report, {k: v for k, v in original.items() if k not in omit})
            _compare(
                original["receipt"],
                {
                    k: report["receipt"][k]
                    for k in (
                        "bytes",
                        "sha256",
                        "matched",
                        "pose_checks",
                        "peak_active",
                    )
                },
            )
            result = {
                "schema": "citiesspire.trip-audit.v1",
                "sha256": report["receipt"]["sha256"],
                "steps": report["steps"],
                "clearance_steps": report["clearance_steps"],
                "midnight": report["midnight"],
                "final": report["final"],
                "trips": [t.result() for t in trips.values()],
            }
            return result, trips
    except (KeyError, TypeError, IndexError, AttributeError, RecursionError) as error:
        raise ValueError(f"Malformed trip evidence: {error}") from error


def check(case: Path, baseline: Path) -> tuple[dict, dict]:
    """Return the west and east trip results after verifying both recordings."""
    report, _ = _audit(case, baseline)
    west, east = report["trips"]
    return west, east


def timing_report(timing: TripTiming) -> str:
    return "\n".join(
        [
            f"  {timing.outcome} · {STEPS} steps/s · Event times in steps from midnight",
            *(
                f"  {label}  {value}"
                for label, value in timing.events + timing.intervals
            ),
        ]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--json", action="store_true", help="Print the audit as JSON")
    parser.add_argument(
        "--save", action="store_true", help="Create CASE/headless.json once"
    )
    args = parser.parse_args()
    try:
        report, trips = _audit(args.case, args.baseline)
        if args.save:
            with (args.case / "headless.json").open("xb") as output:
                output.write(json_bytes(report) + b"\n")
        if args.json:
            print(json.dumps(report))
            return
        print(f"Matched {report['steps']:,} day movements and all 231,000 exits.")
        for result in report["trips"]:
            trip = trips[result["direction"]]
            print(
                f"{trip.road.side.capitalize()}bound {result['class']} {trip.slot:,} "
                f"on route {result['route']}"
            )
            print(timing_report(TripTiming.completed(result)))
            if trip.first_brake:
                tick, old, new, reason = trip.first_brake
                print(
                    f"  First braking at tick {tick} for {reason}, {old} to {new} mm/step."
                )
            if trip.closest:
                gap, tick, slot = trip.closest
                print(
                    f"  Closest same-lane gap {gap} mm behind slot {slot} at tick {tick}."
                )
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
