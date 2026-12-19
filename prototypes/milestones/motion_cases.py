"""Matched, scripted CitiesSpire experiments for the driving comparison.

The legacy increment is the #0004 IncidentFlow rule (incident.py). Its
clock continues when forward speed is zero. The distance variant uses #0007's
forward_distance and smoothstep. Controllers and demand are held fixed.
"""

from dataclasses import dataclass
from itertools import combinations
from math import atan, cos, degrees, radians, sin

import junction as j
from motion import PROFILES
from turn import Vehicle

TARGET = 0
LANES = {1: j.LEFT_Y, 2: j.THROUGH_Y}
LANE_WIDTH = 24
BOUNDS = (-50, 360, 180, 244)
MERGE_CLEAR = 210
EXIT = 340
HORIZONS = {"merge": 160, "brake": 100}
STOP_STEP = 3
RESUME_STEP = 10


@dataclass
class Driver:
    trip: Vehicle
    lane: int
    s: float
    speed: float = 0
    fraction: float = 0
    change_start: float | None = None
    released: bool = False
    angle: float = 0

    @property
    def length(self):
        return PROFILES[self.trip.kind].length


def _pose(driver):
    if driver.lane == 1:
        return driver.s, LANES[1]
    fraction = driver.fraction
    return driver.s, LANES[2] + (LANES[1] - LANES[2]) * fraction


def _snapshot(step, drivers, events, case, distance):
    vehicles = []
    for driver in drivers:
        x, y = _pose(driver)
        changing = driver.change_start is not None and driver.fraction < 1
        lanes = [1, 2] if changing else [1 if driver.fraction == 1 else driver.lane]
        width = 10 if driver.trip.kind == "truck" else 8
        angle = radians(driver.angle)
        half_y = abs(sin(angle)) * driver.length / 2 + abs(cos(angle)) * width / 2
        occupied = [
            lane
            for lane, center in LANES.items()
            if y + half_y > center - LANE_WIDTH / 2
            and y - half_y < center + LANE_WIDTH / 2
        ]
        vehicles.append(
            {
                "id": driver.trip.id,
                "slot": driver.trip.slot,
                "kind": driver.trip.kind,
                "x": x,
                "y": y,
                "speed": driver.speed,
                "length": driver.length,
                "width": width,
                "lanes": lanes,
                "occupied_lanes": occupied,
                "angle": driver.angle,
                "progress": driver.fraction,
            }
        )
    gaps = [
        abs(a["x"] - b["x"]) - (a["length"] + b["length"]) / 2
        for a, b in combinations(vehicles, 2)
        if set(a["lanes"]) & set(b["lanes"])
    ]
    return {
        "step": step,
        "case": case,
        "distance": distance,
        "vehicles": vehicles,
        "queued": sum(driver.speed == 0 for driver in drivers),
        "gap": min(gaps, default=None),
        "events": events,
    }


def simulate(case, seed=42, *, distance=True):
    """Return initial state and every step, with a shared case-specific horizon.

    Merge uses an exclusive throat with staggered waiting heads.
    Brake prescribes a shared nine-unit braking budget to isolate
    movement at standstill. Speed is path
    budget per step, so distance motion may use less forward distance.
    """
    if case not in HORIZONS:
        raise ValueError("unknown motion case")
    specs = [(2, "car", 75)]
    if case == "merge":
        specs += [(1, "truck", 40), (2, "truck", 5), (1, "car", -30)]
    drivers = [
        Driver(Vehicle.seeded(seed, slot, "freeway", kind), lane, x)
        for slot, (lane, kind, x) in enumerate(specs)
    ]
    if case == "brake":
        drivers[0].speed = 9
        drivers[0].released = True
        # Both begin at the same already-changing pose, one quarter of the
        # distance path along. Braking therefore stops visibly mid-change.
        drivers[0].change_start = drivers[0].s - j.LANE_CHANGE_DISTANCE / 4
        drivers[0].fraction = 0.25**2 * (3 - 2 * 0.25)
    frames = [_snapshot(0, drivers, [], case, distance)]
    grant = None
    turn = 2
    for step in range(1, HORIZONS[case] + 1):
        events = []
        just_granted = None
        if case == "merge":
            if grant is not None and (
                grant.s - grant.length / 2 > MERGE_CLEAR
                and (grant.lane == 1 or grant.fraction == 1)
            ):
                events.append(f"clear:{grant.trip.slot}")
                grant = None
            if grant is None:
                waiting = [d for d in drivers if not d.released]
                heads = [d for d in waiting if d.lane == turn] or waiting
                if heads:
                    grant = max(heads, key=lambda d: d.s)
                    just_granted = grant
                    grant.released = True
                    if grant.lane == 2:
                        grant.change_start = grant.s
                    turn = 3 - grant.lane
                    events.append(f"grant:{grant.trip.slot}")
        for driver in drivers:
            if case == "brake":
                if step < RESUME_STEP:
                    driver.speed = max(0, 9 - step * 3)
                else:
                    driver.speed = min(
                        PROFILES[driver.trip.kind].top_speed, driver.speed + 3
                    )
                if step == STOP_STEP:
                    events.append("target_stop")
                if step == RESUME_STEP:
                    events.append("target_resume")
            elif driver.released and driver is not just_granted:
                profile = PROFILES[driver.trip.kind]
                driver.speed = min(
                    profile.top_speed, driver.speed + profile.acceleration
                )
            changing = driver.change_start is not None and driver.fraction < 1
            budget = driver.speed
            if changing and distance:
                assert driver.change_start is not None
                driver.s += j.forward_distance(driver, budget)
                progress = min(
                    1, (driver.s - driver.change_start) / j.LANE_CHANGE_DISTANCE
                )
                driver.fraction = progress**2 * (3 - 2 * progress)
                driver.angle = degrees(atan(j.lane_slope(progress)))
            else:
                driver.s += budget
                if changing:
                    driver.fraction = min(1, driver.fraction + 0.25)
            if changing and driver.fraction == 1:
                events.append(f"change_complete:{driver.trip.slot}")
        drivers = [d for d in drivers if d.s - d.length / 2 <= EXIT]
        frames.append(_snapshot(step, drivers, events, case, distance))
    return frames
