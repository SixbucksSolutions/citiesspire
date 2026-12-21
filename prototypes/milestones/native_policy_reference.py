"""Audit four policy runs against the accepted #0080 day and each other's inputs.

Replay request queues, passes and journeys. Only the selected driver has a
continuous trace. Other drivers' brake counts depend on native instrumentation.
"""

import argparse
import hashlib
import json
from pathlib import Path

from coverage_network import Corridor
from day_demand import DIRECTION_AADT, DIRECTIONS
from native_day_reference import (
    MIDNIGHT,
    SEED,
    SETUP,
    STEPS,
    _compare,
    _Side,
    _snapshot,
)
from native_day_study import inspect, read_report, total
from native_peak_study import integer, require
from native_trip_reference import DAY_SHA256
from sim_identity import json_bytes

MODES = ("mandatory", "all", "mixed", "toggle")
CROSSING = 36
MINUTE = STEPS * 60
END = object()
TRUCK_STOP = sum(range(1250, 0, -38))


def _permission(mode, side, slot, selected):
    if mode == "mandatory":
        return False
    if mode == "all":
        return True
    return slot % 2 == 0 or (mode == "toggle" and side == "west" and slot == selected)


class _Road(_Side):
    """Keep the assigned-route FIFO, swapping each passing pair at return.

    While in the adjacent lane the car cannot cross a link boundary. Count
    its pose on the temporary link when reconciling sampled occupancy.
    """

    def __init__(self, side, graph, net, policy, index):
        super().__init__(side, graph, net)
        self.links = net["links"]
        self.mode = policy["mode"]
        self.selected = policy["west_slot"]
        self.rows = policy["trips"][index]
        require(len(self.rows) == DIRECTION_AADT[side], f"Incomplete {side} trips")
        self.events = iter(policy["events"][index])
        self.changes = [0] * len(self.rows)
        self.passing: dict[int, tuple[int, int, int, int, int]] = {}
        self.reserved: set[int] = set()
        self.offsets = [0] * len(self.links)
        self.trucks = self.waiting = self.offmap = self.transfers = 0

    def birth(self, tick, b):
        slot = b["slot"]
        require(integer(slot) and slot == self.requested, "Out-of-order birth")
        route = self.request(slot)
        trip = self.rows[slot]
        start, admit, end, brakes, braking, waiting, changes, truck, path, enabled = (
            trip
        )
        require(
            all(integer(n) for n in (*trip[:7], path))
            and start == tick <= admit < end
            and path == b["route"] == route
            and truck is (b["class"] == "truck")
            and enabled is _permission(self.mode, self.side, slot, self.selected)
            and (brakes == 0) == (braking == 0)
            and brakes <= braking <= end - admit
            and admit - start <= waiting <= end - start
            and (not changes or (enabled and not truck)),
            f"Invalid {self.side} trip or permission at slot {slot}",
        )
        self.trucks += truck

    def lane(self, tick, event):
        slot, source, dest, start = event
        require(
            integer(slot)
            and self.leg.get(slot, -1) >= 0
            and integer(source, 0, len(self.links) - 1)
            and integer(dest, 0, len(self.links) - 1)
            and type(start) is bool
            and json_bytes(next(self.events, None)) == json_bytes([tick, *event]),
            "Invalid or unmatched lane event",
        )
        row = self.rows[slot]
        home = self.paths[row[8]][self.leg[slot]]
        queue = self.moving[home]
        active = self.passing.get(slot)
        if not active:
            a, b = (self.links[i]["key"].split(".") for i in (source, dest))
            pos = queue.index(slot)
            require(
                start
                and tick % STEPS == 0
                and not row[7]
                and row[9]
                and source == home
                and source not in self.reserved
                and dest not in self.reserved
                and a[1] == b[1] == "deck"
                and a[3:] == b[3:]
                and abs(int(a[2][1:]) - int(b[2][1:])) == 1
                and pos > 0
                and self.rows[queue[pos - 1]][7],
                f"Illegal pass by {self.side} slot {slot}",
            )
            self.passing[slot] = (1, tick, home, dest, queue[pos - 1])
            self.reserved.update((home, dest))
            self.changes[slot] += 1
            return
        phase, prior, original, other, truck = active
        require(
            home == original
            and (source, dest) == ((home, other) if phase == 1 else (other, home))
            and (tick > prior if phase == 2 else tick == prior + CROSSING)
            and start == (phase == 2),
            f"Wrong crossing phase for {self.side} slot {slot}",
        )
        if not start:
            self.offsets[source] -= 1
            self.offsets[dest] += 1
        if phase == 3:
            pos = queue.index(slot)
            require(pos > 0 and queue[pos - 1] == truck, "Passing pair separated")
            queue[pos - 1], queue[pos] = slot, truck
            self.reserved.difference_update((home, other))
            del self.passing[slot]
        else:
            self.passing[slot] = (phase + 1, tick, home, other, truck)

    def movement(self, tick, events, counts):
        for event in events:
            kind, slot = event[:2]
            require(
                integer(slot, 0, self.requested - 1) and slot not in self.passing,
                "Invalid lifecycle slot or unfinished pass",
            )
            row = self.rows[slot]
            if kind == 1:
                self.transfers += 1
            elif kind == 0:
                require(
                    row[1] == tick, f"Admission differs for {self.side} slot {slot}"
                )
            else:
                require(
                    row[2] == tick and self.changes[slot] == row[6],
                    f"Exit or pass count differs for {self.side} slot {slot}",
                )
        self.advance(tick + 1, events, counts)
        self.waiting += counts[3]
        self.offmap += counts[2]

    def check_links(self, rows):
        for queue, delta, (active, _) in zip(
            self.moving, self.offsets, rows, strict=True
        ):
            require(active == len(queue) + delta, f"Wrong {self.side} occupancy")

    def finish(self):
        require(
            self.requested == self.arrived == len(self.rows)
            and not self.passing
            and next(self.events, END) is END
            and self.waiting == sum(row[5] for row in self.rows)
            and self.offmap == sum(row[1] - row[0] for row in self.rows)
            and self.travel_steps == sum(row[2] + 1 - row[0] for row in self.rows),
            f"Unreconciled {self.side} ledger",
        )


class _Trajectory:
    def __init__(self, road, policy):
        self.slot = road.selected
        self.row = road.rows[self.slot]
        self.poses = iter(policy["trajectory"])
        self.truck_poses = iter(policy["truck"])
        self.truck_front = None
        self.leader = None
        self.return_tick = None
        self.link = None
        self.speed = self.front = self.brakes = self.braking = self.stops = 0
        self.slowing = False

    def observe(self, tick, road):
        if not self.row[1] <= tick < self.row[2]:
            return
        pose = next(self.poses, None)
        if pose is None or not all(integer(x) for x in pose):
            raise ValueError("Missing pose")
        clock, link, front, speed = pose
        leg = road.leg[self.slot]
        path = road.paths[self.row[8]]
        actual = path[leg]
        change = road.passing.get(self.slot)
        if change and change[0] >= 2:
            actual = change[3]
        if change:
            self.leader = change[4]
            if change[0] in (1, 3):
                require(speed**2 + 100**2 <= 1429**2, "Excess speed during crossing")
        if self.leader is not None:
            self._truck(tick, path[leg], front, change)
        truck = self.row[7]
        length = 12000 if truck else 4500
        prior = length if self.link is None else self.front
        if self.link is not None and self.link != link and self.link == path[leg - 1]:
            prior -= road.links[self.link]["length_mm"]
        require(
            clock == tick
            and link == actual
            and front == prior + speed
            and front
            < road.links[link]["length_mm"] + (length if leg == len(path) - 1 else 0)
            and speed <= (1250 if truck else 1429)
            and (
                self.link is None or -38 <= speed - self.speed <= (10 if truck else 18)
            ),
            "Wrong tagged trajectory",
        )
        if tick + 1 == self.row[2]:
            require(
                leg == len(path) - 1
                and 0 < road.links[link]["length_mm"] + length - front <= max(speed, 1),
                "Premature tagged exit",
            )
        slowing = speed < self.speed
        self.brakes += slowing and not self.slowing
        self.braking += slowing
        self.stops += speed == 0
        self.link, self.front, self.speed, self.slowing = link, front, speed, slowing

    def _truck(self, tick, home, car_front, change):
        pose = next(self.truck_poses, None)
        if pose is None or not all(integer(x) for x in pose):
            raise ValueError("Missing truck pose")
        clock, slot, link, front, speed = pose
        require(
            clock == tick
            and slot == self.leader
            and link == home
            and speed == 1250
            and (self.truck_front is None or front == self.truck_front + speed),
            "Wrong passing leader or truck motion",
        )
        if self.truck_front is None:
            # Events precede motion. Recover the truck's previous front and
            # recompute the reserved return from the pre-movement difference.
            difference = front - speed - self.front
            require(
                self.front >= 100_000
                and self.speed >= 1250
                and 14000 + TRUCK_STOP - 1250 <= difference <= 50_000,
                "Invalid starting positions for pass",
            )
            needed = difference + 6500 + TRUCK_STOP
            self.return_tick = tick + CROSSING + 10 + (needed + 178) // 179
        if change and change[0] == 3:
            require(change[1] == self.return_tick, "Wrong reserved return tick")
        if change is None:
            require(car_front - front >= 4500 + 2000, "Incomplete pass")
            self.truck_front = self.leader = None
        else:
            if change[0] == 1:
                require(front - car_front >= 12000 + 2000, "Insufficient starting gap")
            self.truck_front = front

    def finish(self):
        require(
            next(self.poses, END) is END
            and next(self.truck_poses, END) is END
            and self.leader is None
            and self.row[3:6]
            == [self.brakes, self.braking, self.stops + self.row[1] - self.row[0]],
            "Unreconciled tagged brakes or waiting",
        )


def _reports(root):
    reports = {}
    for mode in MODES:
        case = root / mode
        for name in ("summary.json", "day.jsonl", "policy.json"):
            require((case / name).is_file(), f"Missing {mode}/{name}")
        report = reports[mode] = read_report(case)
        require(report["passed"] and "follow" not in report, f"Incomplete {mode} run")
        if mode == "mandatory":
            require(
                report["receipt"]["sha256"] == DAY_SHA256, "Baseline differs from #0080"
            )
        receipt = report["policy"]
        selected = reports["mandatory"]["policy"]["west_slot"]
        require(
            integer(selected, 1, DIRECTION_AADT["west"] - 1) and selected % 2 == 1,
            "Need one odd west slot in all four runs",
        )
        _compare(receipt, {"mode": mode, "west_slot": selected})
    return reports


def _read_policy(case, receipt):
    path = case / "policy.json"
    require(
        integer(receipt["bytes"], 1, 128 * 1024**2)
        and path.stat().st_size == receipt["bytes"],
        "Wrong policy size",
    )
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == receipt["sha256"], "Policy bytes changed"
    )
    policy = json.loads(raw)
    _compare(
        policy,
        {
            "schema": "citiesspire.policy-day.v1",
            "mode": receipt["mode"],
            "west_slot": receipt["west_slot"],
        },
    )
    require(len(policy["trips"]) == len(policy["events"]) == 2, "Need both directions")
    return policy


def _inputs(mode, tick, births, reference):
    # The mandatory stream is pinned byte-for-byte to the approved #0080
    # reference. Bind each other run to its entire birth list for each second,
    # including empty seconds, both entity records, classes and assigned paths.
    if tick % STEPS or tick >= MIDNIGHT:
        require(births == [], "Birth outside departure window")
        return
    digest = hashlib.sha256(json_bytes(births)).digest()
    if mode == "mandatory":
        reference.append(digest)
    else:
        require(
            reference[tick // STEPS] == digest, "Births or routes differ from #0080"
        )


def _roads(setup, policy):
    expected = dict(SETUP)
    mode = policy["mode"]
    if mode != "mandatory":
        expected["lane_policy"] = {
            "mode": mode,
            "toggle_slot": policy["west_slot"] if mode == "toggle" else None,
        }
    require(set(setup) == {*expected, "networks"}, "Unexpected policy setup")
    _compare(setup, expected)
    graph = Corridor(SEED)
    return {
        side: _Road(side, graph, net, policy, i)
        for i, (side, net) in enumerate(zip(DIRECTIONS, setup["networks"], strict=True))
    }


def _run(case, report, reference):
    policy = _read_policy(case, report["policy"])
    mode = policy["mode"]
    samples = iter(policy["samples"])
    digest = hashlib.sha256()
    size = poses = peak = peak_at = waiting = offmap = 0
    steps = report["steps"]
    roads = {}
    trajectory = None
    networks = []
    tick = 0
    try:
        with (case / "day.jsonl").open("rb") as stream:
            for tick in range(steps):
                raw = stream.readline(262145)
                require(
                    len(raw) <= 262144 and raw.endswith(b"\n"),
                    "Missing or invalid day frame",
                )
                digest.update(raw)
                size += len(raw)
                frame = json.loads(raw)
                sample = frame["state"]["sample"]
                require(
                    frame["tick"] == tick
                    and frame["substep"] == tick % STEPS
                    and sample["second"] == tick // STEPS
                    and type(frame["tick"])
                    is type(frame["substep"])
                    is type(sample["second"])
                    is int
                    and frame["schema"] == "citiesspire.turn.v2"
                    and frame["scenario"] == "full_day"
                    and frame["event"] == "day_frame"
                    and frame["seed"] == SEED
                    and type(frame["seed"]) is int
                    and frame["case"] == frame["road_ids"] == {}
                    and ("setup" in frame) == (tick == 0),
                    "Wrong workday clock or header",
                )
                if not tick:
                    networks = frame["setup"]["networks"]
                    roads = _roads(frame["setup"], policy)
                    trajectory = _Trajectory(roads["west"], policy)
                births = sample["births"]
                _inputs(mode, tick, births, reference)
                for b in births:
                    roads[b["direction"]].birth(tick, b)
                counts = sample["counts"]
                if "lane_events" in sample:
                    for road, changes in zip(
                        roads.values(), sample["lane_events"], strict=True
                    ):
                        for event in changes:
                            road.lane(tick, event)
                for road, events, c in zip(
                    roads.values(), sample["events"], counts, strict=True
                ):
                    road.movement(tick, events, c)
                if trajectory is not None:
                    trajectory.observe(tick, roads["west"])
                elapsed = tick + 1
                west, east = counts
                active = west[1] + east[1]
                poses += active
                if active > peak:
                    peak, peak_at = active, elapsed
                waiting = max(waiting, west[3] + east[3])
                offmap = max(offmap, west[2] + east[2])
                if elapsed % MINUTE == 0 or elapsed == steps:
                    require(
                        json_bytes(next(samples, None))
                        == json_bytes([elapsed, west[3], east[3], west[2], east[2]]),
                        "Wrong queue sample",
                    )
                sampled = elapsed % (5 * MINUTE if elapsed <= MIDNIGHT else MINUTE) == 0
                require(
                    ("view" in sample) == (sampled or elapsed == steps)
                    and ("peak" in sample) == (elapsed == steps),
                    "Missing or misplaced road snapshot",
                )
                if elapsed == report["peak_elapsed"] or "view" in sample:
                    trucks = sum(r.trucks for r in roads.values())
                    if elapsed == report["peak_elapsed"]:
                        inspect(report["peak"], elapsed, counts, networks)
                        _snapshot(report["peak"], dict(roads), elapsed, trucks)
                    if "view" in sample:
                        inspect(sample["view"], elapsed, counts, networks)
                        _snapshot(sample["view"], dict(roads), elapsed, trucks)
                if elapsed == MIDNIGHT:
                    _compare(report, {"midnight": sample["view"]})
                if elapsed == steps:
                    _compare(report, {"final": sample["view"], "peak": sample["peak"]})
            require(not stream.read(1), "Extra movement after final exit")
        require(next(samples, END) is END, "Extra queue sample")
        if trajectory is None:
            raise ValueError("No selected trajectory")
        trajectory.finish()
        for road in roads.values():
            road.finish()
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
                "trucks_arrived": [r.trucks for r in roads.values()],
                "route_counts": [r.route_counts for r in roads.values()],
                "transfers": [r.transfers for r in roads.values()],
                "arrived_travel_steps": [r.travel_steps for r in roads.values()],
                "last_exit_elapsed": [r.last_exit for r in roads.values()],
            },
        )
        _compare(
            report["policy"],
            {
                "waiting_steps": [r.waiting for r in roads.values()],
                "offmap_steps": [r.offmap for r in roads.values()],
            },
        )
    except (
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        RecursionError,
    ) as exc:
        raise ValueError(f"tick {tick}: {exc}") from exc
    return {
        "day": digest.hexdigest(),
        "policy": report["policy"]["sha256"],
        "steps": steps,
        "midnight": total(report["midnight"], "unfinished"),
        "peak_waiting": waiting,
        "clearance_steps": report["clearance_steps"],
        "waiting_steps": sum(r.waiting for r in roads.values()),
        "brake_starts": sum(row[3] for r in roads.values() for row in r.rows),
        "passes": sum(sum(r.changes) for r in roads.values()),
    }


def check(root: Path) -> dict:
    """Stream one run at a time, retaining only the baseline birth digests."""
    mode = "setup"
    try:
        reports = _reports(root)
        reference: list[bytes] = []
        cases = {}
        for mode in MODES:
            cases[mode] = _run(root / mode, reports[mode], reference)
        return {
            "schema": "citiesspire.lane-audit.v1",
            "west_slot": reports["mandatory"]["policy"]["west_slot"],
            "cases": cases,
        }
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        RecursionError,
    ) as exc:
        raise ValueError(f"Policy audit {mode}: {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--save", action="store_true", help="Create audit.json once")
    args = parser.parse_args()
    try:
        result = check(args.directory)
        if args.save:
            with (args.directory / "audit.json").open("xb") as output:
                output.write(json_bytes(result) + b"\n")
        print(
            f"Matched all 231,000 trips per run. Toggled west slot {result['west_slot']}."
        )
        for mode, case in result["cases"].items():
            print(
                f"{mode}: {case['steps']:,} steps, {case['passes']:,} passes, "
                f"{case['waiting_steps']:,} waiting steps, {case['brake_starts']:,} braking episodes."
            )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
