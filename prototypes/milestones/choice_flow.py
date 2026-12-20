"""Illustrative, deterministic freeway lane decisions; map units per substep.

This is a synthetic behavior comparison, not a calibrated traffic model.
Lateral motion spends the same distance budget as forward motion (junction #0038).
"""

from collections.abc import Callable
from dataclasses import dataclass
from math import hypot, sqrt
from random import Random
from typing import Protocol

from sim_identity import creation

STEPS = 12
LENGTH, MERGE_END, EXIT, GAP = 820, 350, 650, 7.0
LANE_SPACING = 24
LANES = {lane: (lane - 1) * LANE_SPACING for lane in (1, 2, 3)}
MODES = ("required", "solo", "mixed", "all")
CHANGE = 72.0
BRAKE = 0.32
ACCEL = 0.12


def demand(seed):
    """Arrival times and personalities are independent of permission policy."""
    rng = Random(seed)
    selection = Random(seed + 5519)
    result = []
    for slot in range(28):
        arrival = 12 if slot == 0 else 0 if slot == 1 else 18 + (slot - 2) * 7
        lane = 2 if slot < 2 else (3 if slot % 4 == 0 else 1 if slot % 3 == 0 else 2)
        kind = "truck" if slot == 1 or slot % 7 == 0 and slot else "car"
        record = creation(
            seed,
            "vehicle",
            slot,
            created_tick=arrival // STEPS,
            created_substep=arrival % STEPS,
            world="lane_lab",
        )
        result.append(
            {
                "slot": slot,
                "id": record["id"],
                "kind": kind,
                "arrival": arrival,
                "lane": lane,
                "route": "exit" if lane != 1 and slot % 5 == 4 else "through",
                "created_tick": record["created_tick"],
                "created_substep": record["created_substep"],
                "profile": {
                    "patience": rng.randrange(4, 13),
                    "threshold": rng.randrange(8, 18),
                    "cooldown": rng.randrange(35, 65),
                    "mixed": slot == 0 or selection.random() < 0.6,
                },
            }
        )
    return result


@dataclass
class Body:
    trip: dict
    lane: int
    x: float = 0.0
    speed: float = 0.0
    target: int | None = None
    start: float = 0.0
    reason: str = "required"
    last: int = -1000
    delayed: int = 0
    braking: bool = False

    @property
    def length(self):
        return 24.0 if self.trip["kind"] == "truck" else 14.0

    @property
    def top(self):
        return 1.8 if self.trip["kind"] == "truck" else 3.5

    @property
    def lanes(self):
        return [self.lane] if self.target is None else [self.lane, self.target]

    def row(self):
        fraction = min(1.0, max(0.0, (self.x - self.start) / CHANGE))
        y = float((self.lane - 1) * LANE_SPACING)
        if self.target is not None:
            y += (
                (self.target - self.lane)
                * LANE_SPACING
                * fraction**2
                * (3 - 2 * fraction)
            )
        return {
            "slot": self.trip["slot"],
            "id": self.trip["id"],
            "kind": self.trip["kind"],
            "x": round(self.x, 7),
            "y": round(y, 7),
            "speed": round(self.speed, 7),
            "length": self.length,
            "lane": self.lane,
            "target": self.target,
            "lanes": self.lanes,
            "stopped": self.speed == 0,
        }


def ahead(body, cars, lane):
    candidates = [
        other
        for other in cars
        if other is not body and lane in other.lanes and other.x >= body.x
    ]
    return min(
        candidates, key=lambda other: (other.x, other.trip["slot"]), default=None
    )


class LeaderLookup(Protocol):
    """Read-only leader queries with explicit notifications of world changes."""

    def begin_step(self, step: int, cars: list[Body]) -> None: ...

    def update(self, body: Body) -> None: ...

    def remove(self, body: Body) -> None: ...

    def find(self, body: Body, cars: list[Body], lane: int) -> Body | None: ...


class StepDispatcher(Protocol):
    """Execute both ordered phases synchronously before returning."""

    def step(
        self,
        step: int,
        cars: list[Body],
        decide: Callable[[Body], None],
        move: Callable[[Body], None],
    ) -> None: ...


class RouteControl(Protocol):
    """Choose a legal continuation before steering, then record actual crossings."""

    def plan(self, body: Body, step: int, events: list) -> bool: ...

    def limit(self, body: Body) -> float: ...

    def entered(self, body: Body, events: list) -> None: ...


class PythonLookup:
    """Reference lookup; mutations need no index maintenance."""

    def begin_step(self, step: int, cars: list[Body]) -> None:
        pass

    def update(self, body: Body) -> None:
        pass

    def remove(self, body: Body) -> None:
        pass

    def find(self, body: Body, cars: list[Body], lane: int) -> Body | None:
        return ahead(body, cars, lane)


def room(body, cars, lane, lookup: LeaderLookup | None = None):
    leader = (
        ahead(body, cars, lane) if lookup is None else lookup.find(body, cars, lane)
    )
    return 10000.0 if leader is None else leader.x - leader.length - body.x - GAP


def safe_change(body, cars, target):
    """Conservative stationary-obstacle stopping room at both new neighbors."""
    for other in cars:
        if other is body or target not in other.lanes:
            continue
        if other.x >= body.x:
            clearance = other.x - other.length - body.x - GAP
            if clearance < body.speed**2 / (2 * BRAKE) + body.speed:
                return False
        else:
            clearance = body.x - body.length - other.x - GAP
            if clearance < other.speed**2 / (2 * BRAKE) + other.speed:
                return False
    return True


def following_speed(car: Body, available: float) -> float:
    """Apply acceleration, speed and braking limits in one movement step."""
    speed = min(
        car.top,
        car.speed + ACCEL,
        max(0, sqrt(BRAKE**2 + 2 * BRAKE * max(0, available)) - BRAKE),
    )
    return 0.0 if speed < 1e-9 else speed


class Trial:
    """One completely drained matched policy run, with fixed-step snapshots."""

    def __init__(
        self,
        seed=42,
        mode="required",
        *,
        requests=None,
        length: float = LENGTH,
        rear_exit=False,
        max_steps=1201,
        record_yields=False,
        lookup: LeaderLookup | None = None,
        stop_x=None,
        open_step=0,
        decision=None,
        exit_only_lane: int | None = None,
        dispatcher: StepDispatcher | None = None,
        optional_horizon=EXIT,
        record_brakes=False,
        routing: RouteControl | None = None,
        merge_ramp=True,
        step_clock: Callable[[int], None] | None = None,
        movement_limit: Callable[[Body], float] | None = None,
    ):
        if mode not in MODES:
            raise ValueError("Unknown lane policy")
        self.mode = mode
        self.requests = demand(seed) if requests is None else requests
        self.length = length
        self.rear_exit = rear_exit
        self.max_steps = max_steps
        self.record_yields = record_yields
        self.lookup = lookup
        self.dispatcher = dispatcher
        self.optional_horizon = optional_horizon
        self.record_brakes = record_brakes
        self.routing = routing
        self.step_clock = step_clock
        self.movement_limit = movement_limit
        # The original ramp ends in lane 3. A through deck supplies its own
        # steering policy and has no such stop line.
        if not merge_ramp and decision is None:
            raise ValueError("A through deck requires a lane policy")
        self.merge_ramp = merge_ramp
        self.stop_x = stop_x
        self.open_step = open_step
        self.decision = decision
        self.exit_only_lane = exit_only_lane
        self.frames = []
        self.outcomes = {
            r["slot"]: {
                "slot": r["slot"],
                "id": r["id"],
                "status": "unfinished",
                "travel": None,
                "braking": 0,
                "waiting": 0,
                "required": 0,
                "optional": 0,
            }
            for r in self.requests
        }
        self._simulate()
        self.end = len(self.frames) - 1

    def at(self, step):
        return self.frames[min(self.end, max(0, int(step)))]

    def _simulate(self):
        lookup = self.lookup
        find = ahead if lookup is None else lookup.find
        cars = []
        pending = []
        peak = 0
        yielded = set()
        if self.step_clock is not None:
            self.step_clock(0)
        for step in range(self.max_steps):
            events = []
            stranded = set()
            pending.extend(r for r in self.requests if r["arrival"] == step)
            for trip in pending[:]:
                lane = trip["lane"]
                if all(lane not in c.lanes or c.x - c.length >= GAP for c in cars):
                    cars.append(Body(trip, lane))
                    pending.remove(trip)
            if lookup is not None:
                lookup.begin_step(step, cars)

            def decide(
                car: Body, *, step=step, events=events, stranded=stranded
            ) -> None:
                slot = car.trip["slot"]
                if self.routing is not None and not self.routing.plan(
                    car, step, events
                ):
                    stranded.add(slot)
                    return
                if car.target is not None:
                    return
                required = self.merge_ramp and car.lane == 3
                allowed = (
                    self.mode == "all"
                    or self.mode == "solo"
                    and slot == 0
                    or (self.mode == "mixed" and car.trip["profile"]["mixed"])
                )
                if self.decision is not None:
                    target, reason, want = self.decision(car, cars, step)
                elif required:
                    target = 2
                    reason = "required"
                    want = car.x >= 55
                else:
                    target = 3 - car.lane
                    reason = "optional"
                    leader = find(car, cars, car.lane)
                    target_leader = find(car, cars, target)
                    target_top = (
                        car.top
                        if target_leader is None
                        else min(car.top, target_leader.top)
                    )
                    profile = car.trip["profile"]
                    car.delayed = (
                        car.delayed + 1 if leader and leader.top < car.top else 0
                    )
                    predicted = (
                        0
                        if leader is None
                        else max(
                            0,
                            (self.optional_horizon - car.x)
                            * (1 / leader.top - 1 / target_top),
                        )
                    )
                    want = (
                        allowed
                        and car.trip["route"] == "through"
                        and car.x + CHANGE + car.length < self.optional_horizon
                        and car.delayed >= profile["patience"]
                        and predicted >= profile["threshold"]
                        and step - car.last >= profile["cooldown"]
                        and room(car, cars, target, lookup)
                        > room(car, cars, car.lane, lookup) + 20
                    )
                if want and safe_change(car, cars, target):
                    car.target, car.start, car.reason = target, car.x, reason
                    if lookup is not None:
                        lookup.update(car)
                    self.outcomes[slot][reason] += 1
                    events.append(
                        {
                            "event": "start",
                            "slot": slot,
                            "reason": reason,
                            "source": car.lane,
                            "target": target,
                        }
                    )
                elif want and self.record_yields and slot not in yielded:
                    yielded.add(slot)
                    events.append({"event": "yield", "slot": slot, "reason": "gap"})

            def move(car: Body, *, step=step, events=events, stranded=stranded) -> None:
                out = self.outcomes[car.trip["slot"]]
                if car.trip["slot"] in stranded:
                    # Retire in movement order so ownership and lookup agree.
                    out["status"] = "unserved"
                    events.append(
                        {"event": "no_route", "slot": car.trip["slot"], "at": car.row()}
                    )
                    cars.remove(car)
                    if lookup is not None:
                        lookup.remove(car)
                    return
                available = min(room(car, cars, lane, lookup) for lane in car.lanes)
                if self.movement_limit is not None:
                    available = min(available, self.movement_limit(car) - car.x)
                if self.routing is not None:
                    available = min(available, self.routing.limit(car) - car.x)
                if self.merge_ramp and car.lane == 3 and car.target is None:
                    available = min(
                        available, MERGE_END - CHANGE - car.length - car.x - GAP
                    )
                if self.stop_x is not None and step < self.open_step:
                    available = min(available, self.stop_x - car.x)
                speed = following_speed(car, available)
                braking = speed < car.speed - 0.025
                if braking and not car.braking:
                    out["braking"] += 1
                    if self.decision is not None or self.record_brakes:
                        events.append({"event": "brake", "slot": car.trip["slot"]})
                car.braking = braking
                car.speed = speed
                if speed == 0:
                    out["waiting"] += 1
                distance = speed
                if car.target is not None:
                    f = (car.x - car.start) / CHANGE
                    peak_f = max(f, min(0.5, f + speed / CHANGE))
                    slope = (
                        LANE_SPACING * 6 * peak_f * (1 - peak_f) / CHANGE
                        if f < 1
                        else 0
                    )
                    distance /= hypot(1, slope)
                car.x += distance
                if car.target is not None and car.x - car.length >= car.start + CHANGE:
                    events.append(
                        {
                            "event": "finish",
                            "slot": car.trip["slot"],
                            "reason": car.reason,
                            "source": car.lane,
                            "target": car.target,
                        }
                    )
                    car.lane, car.target, car.last = car.target, None, step
                if self.routing is not None:
                    self.routing.entered(car, events)
                if lookup is not None:
                    lookup.update(car)
                exit_route = car.trip["route"] == "exit"
                # An exit-only lane and the mainline each have a rear-clear
                # destination gate. The old side-exit cases leave earlier.
                side_exit = exit_route and self.exit_only_lane is None
                gate = EXIT if side_exit else self.length
                if (car.x - (car.length if self.rear_exit else 0)) >= gate and (
                    not side_exit or car.lane == 2
                ):
                    out["status"] = "completed"
                    out["travel"] = step - car.trip["arrival"] + 1
                    if self.exit_only_lane is not None:
                        took_exit = car.lane == self.exit_only_lane
                        out["branch"] = "exit" if took_exit else "through"
                        if took_exit != exit_route:
                            out["status"] = "missed"
                    events.append({"event": "complete", "slot": car.trip["slot"]})
                    cars.remove(car)
                    if lookup is not None:
                        lookup.remove(car)

            if self.dispatcher is None:
                # Stable front-first phases preserve reservation and movement order.
                for car in sorted(cars, key=lambda c: (-c.x, c.trip["slot"])):
                    decide(car)
                for car in sorted(cars, key=lambda c: (-c.x, c.trip["slot"])):
                    move(car)
            else:
                self.dispatcher.step(step, cars, decide, move)
            for trip in pending:
                self.outcomes[trip["slot"]]["waiting"] += 1
            queued = len(pending) + sum(c.speed == 0 for c in cars)
            peak = max(peak, queued)
            finished = sum(o["status"] != "unfinished" for o in self.outcomes.values())
            requested = sum(r["arrival"] <= step for r in self.requests)
            unserved = (
                sum(o["status"] == "unserved" for o in self.outcomes.values())
                if self.routing is not None
                else 0
            )
            self.frames.append(
                {
                    "step": step,
                    "vehicles": [
                        c.row() for c in sorted(cars, key=lambda c: c.trip["slot"])
                    ],
                    "events": events,
                    "counts": {
                        "requested": requested,
                        "completed": finished - unserved,
                        **({"unserved": unserved} if self.routing is not None else {}),
                        "unfinished": (
                            requested
                            if self.routing is not None
                            else len(self.requests)
                        )
                        - finished,
                        "queued": queued,
                        "offmap": len(pending),
                        "peak": peak,
                        **{
                            k: sum(o[k] for o in self.outcomes.values())
                            for k in ("braking", "required", "optional", "waiting")
                        },
                    },
                }
            )
            if self.step_clock is not None:
                self.step_clock(step + 1)
            if finished == len(self.requests):
                break
