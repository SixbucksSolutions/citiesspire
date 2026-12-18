"""Matched deterministic guidance experiment with distances in map pixels.

In this unsignalized junction, a left turn reserves the conflict until
its tail clears. Advice cannot create a gap.
"""

from dataclasses import dataclass
from math import atan, cos, degrees, hypot, pi, sin, sqrt

from motion import GAP, PROFILES, STEPS
from turn import Vehicle

WIDTH, HEIGHT = 640, 360
LEFT_Y, THROUGH_Y, OPPOSING_Y = 200, 224, 164
NORTH_X = 332
BOX = (300, 146, 356, 242)
BLOCK_EXTENT = (318, 64, 346, 118)
STOP_X, CUTOFF_X = 286, 244
EARLY_GUIDANCE, LATE_GUIDANCE = 0, 5
RELEASE_TICK, TICKS = 14, 65
LANE_CHANGE_DISTANCE = 120
ARC_LENGTH = pi * 16
TURN_END = 300 + ARC_LENGTH + 168


@dataclass
class Car:
    trip: Vehicle
    lane: str
    s: float
    speed: float = 0
    change_start: float | None = None
    crossed: bool = False

    @property
    def length(self):
        return PROFILES[self.trip.kind].length


def demand(seed):
    """The exact same identified physical arrivals in both experiments."""
    specs = [
        (0, "through", "car", 102),
        (1, "left", "truck", 260),
        (2, "opposing", "car", 360),
        (3, "north", "truck", 132),
        (4, "through", "car", 60),
        (5, "left", "car", 50),
        (6, "through", "truck", 25),
    ]
    return [
        Car(
            Vehicle.seeded(seed, slot, lane, kind),
            lane,
            s,
            speed=PROFILES[kind].top_speed if slot == 0 else 0,
        )
        for slot, lane, kind, s in specs
    ]


def lane_slope(fraction):
    """Derivative of the lateral smoothstep with respect to forward distance."""
    return (LEFT_Y - THROUGH_Y) * 6 * fraction * (1 - fraction) / LANE_CHANGE_DISTANCE


def forward_distance(car, budget):
    """Spend one distance budget on forward and lateral travel together."""
    if car.change_start is None or not budget:
        return budget
    start = (car.s - car.change_start) / LANE_CHANGE_DISTANCE
    end = start + budget / LANE_CHANGE_DISTANCE
    # The steepest part of the path is halfway across. Bound the entire
    # substep by the steepest slope we can reach, including the final step.
    peak = max(start, min(end, 0.5))
    return budget / hypot(1, lane_slope(peak))


def pose(car):
    if car.lane == "opposing":
        return car.s, OPPOSING_Y, 180
    if car.lane == "north":
        return NORTH_X, car.s, 270
    if car.lane == "through":
        return car.s, THROUGH_Y, 0
    if car.s <= 300:
        if car.change_start is None:
            return car.s, LEFT_Y, 0
        fraction = (car.s - car.change_start) / LANE_CHANGE_DISTANCE
        y = THROUGH_Y + (LEFT_Y - THROUGH_Y) * fraction**2 * (3 - 2 * fraction)
        return car.s, y, degrees(atan(lane_slope(fraction)))
    if car.s < 300 + ARC_LENGTH:
        theta = (car.s - 300) / 32
        return 300 + 32 * sin(theta), 168 + 32 * cos(theta), -theta * 180 / pi
    return NORTH_X, 168 - (car.s - 300 - ARC_LENGTH), 270


def simulate(seed=42, *, early=True, blocked=True, release_tick=RELEASE_TICK):
    """Sample every fixed substep, including the untouched initial state.

    Waiting integrates stopped vehicle time in city ticks. Vehicles begin on
    the map (no hidden arrival backlog). Completion requires the whole body to
    leave the map. Priority clearance conservatively reserves a long safe gap.
    """
    cars = demand(seed)
    frames = []
    completed = missed = 0
    stopped_steps = 0
    advised = False
    owner = None
    status = "Following the through lane"

    def snapshot(step, events):
        now = step / STEPS
        vehicles = []
        for car in sorted(cars, key=lambda c: c.trip.slot):
            x, y, angle = pose(car)
            vehicles.append(
                {
                    "slot": car.trip.slot,
                    "id": car.trip.id,
                    "kind": car.trip.kind,
                    "x": x,
                    "y": y,
                    "angle": angle % 360,
                    "speed": car.speed,
                }
            )
        return {
            "tick": step // STEPS,
            "substep": step % STEPS,
            "vehicles": vehicles,
            "target_slot": 0,
            "status": status,
            "blocked": blocked and now < release_tick,
            "completed": completed,
            "unfinished": len(cars),
            "waiting": stopped_steps / STEPS,
            "missed": missed,
            "queued": sum(c.speed == 0 for c in cars),
            "events": events,
        }

    frames.append(snapshot(0, []))
    for step in range(1, TICKS * STEPS + 1):
        now = (step - 1) / STEPS
        events = []
        target = next((c for c in cars if c.trip.slot == 0), None)
        if not advised and now >= (EARLY_GUIDANCE if early else LATE_GUIDANCE):
            advised = True
            if target:
                # Reserve the complete swept lane-change interval. Predict
                # leaders stopped: advice must never force them to make room.
                end = target.s + LANE_CHANGE_DISTANCE
                safe = end <= CUTOFF_X and all(
                    c.lane != "left"
                    or c.s - c.length / 2 - GAP >= end + target.length / 2
                    or c.s + c.length / 2 + GAP <= target.s - target.length / 2
                    for c in cars
                    if c is not target
                )
                if safe:
                    target.lane = "left"
                    target.change_start = target.s
                    events.append("target_lane_change")
                    status = "Moving into a safe gap in the turn lane"
                else:
                    status = "No room to finish changing lanes before the solid line"
        # A committed turn retains exclusive occupancy until its tail is north
        # of the box. Oncoming traffic otherwise has unconditional priority.
        if owner is not None:
            holder = next((c for c in cars if c.trip.slot == owner), None)
            if holder is None or pose(holder)[1] + holder.length / 2 < BOX[1] - GAP:
                owner = None
        for lane in ("north", "opposing", "left", "through"):
            group = sorted(
                (c for c in cars if c.lane == lane),
                key=lambda c: (
                    c.s if lane in ("north", "opposing") else -c.s,
                    c.trip.slot,
                ),
            )
            leader = None
            for car in group:
                profile = PROFILES[car.trip.kind]
                direction = -1 if lane in ("north", "opposing") else 1
                limit = 10000.0
                if leader:
                    limit = (
                        direction * (leader.s - car.s)
                        - (leader.length + car.length) / 2
                        - GAP
                    )
                # The moving car still occupies the through lane until the
                # change is complete, even if it has to brake midway.
                if (
                    lane == "through"
                    and target
                    and target.change_start is not None
                    and car.s < target.s
                ):
                    limit = min(
                        limit, target.s - car.s - (car.length + target.length) / 2 - GAP
                    )
                if lane == "north" and blocked and now < release_tick:
                    limit = min(limit, max(0, car.s - 132))
                if lane == "opposing" and owner is not None and car.s > 370:
                    limit = min(limit, max(0, car.s - 370 - car.length / 2))
                if lane == "left" and not car.crossed:
                    opposing = any(
                        c.lane == "opposing" and 250 < c.s < 570 for c in cars
                    )
                    # Storage is measured beyond the box for the WHOLE body.
                    north = [c for c in cars if c.lane == "north"]
                    storage = min(
                        (BOX[1] - (c.s + c.length / 2) - GAP for c in north),
                        default=10000,
                    )
                    allowed = (
                        owner is None and not opposing and storage >= car.length + GAP
                    )
                    if not allowed:
                        limit = min(limit, max(0, STOP_X - car.s))
                        if car.s > STOP_X - 25:
                            # Queueing behind a committed leader is not yielding
                            # to an oncoming car. Report the actual reason.
                            reason = (
                                "queue_wait"
                                if leader or owner is not None
                                else "yield"
                                if opposing
                                else "box_wait"
                            )
                            prefix = "target" if car is target else "leader"
                            events.append(f"{prefix}_{reason}")
                            if car is target:
                                status = {
                                    "queue_wait": "Waiting behind the turning truck",
                                    "yield": "Yielding to oncoming traffic",
                                    "box_wait": "Waiting for space beyond the junction",
                                }[reason]
                    elif car.s >= STOP_X - 1:
                        owner = car.trip.slot
                        car.crossed = True
                        if car is target:
                            events.append("target_cross")
                            status = "Turning legally through the clear junction"
                if lane == "left" and car.crossed:
                    for downstream in (c for c in cars if c.lane == "north"):
                        position = 300 + ARC_LENGTH + 168 - downstream.s
                        limit = min(
                            limit,
                            position
                            - car.s
                            - (car.length + downstream.length) / 2
                            - GAP,
                        )
                room = max(0, limit)
                speed = min(
                    profile.top_speed,
                    car.speed + profile.acceleration / STEPS,
                    sqrt(2 * profile.braking * room),
                    room * STEPS,
                )
                car.s += direction * forward_distance(car, speed / STEPS)
                if (
                    car.change_start is not None
                    and car.s >= car.change_start + LANE_CHANGE_DISTANCE
                ):
                    car.change_start = None
                    events.append("target_lane_ready")
                    status = "Approaching the junction in the turn lane"
                car.speed = speed
                if speed < 0.05:
                    stopped_steps += 1
                leader = car
                if (
                    car is target
                    and lane == "through"
                    and car.s >= CUTOFF_X
                    and missed == 0
                ):
                    missed = 1
                    events.append("target_miss")
                    status = "Too late to change lanes. Continuing straight."
        departed = [
            c
            for c in cars
            if (c.lane == "left" and c.s - c.length / 2 > TURN_END)
            or (c.lane == "through" and c.s - c.length / 2 > WIDTH)
            or (c.lane in ("north", "opposing") and c.s + c.length / 2 < 0)
        ]
        for car in departed:
            cars.remove(car)
            completed += 1
            if car is target:
                events.append("target_completed")
                status = (
                    "Trip complete"
                    if not missed
                    else "Exited straight ahead after missing the turn"
                )
        frames.append(snapshot(step, events))
    return frames


def schedule(seed=42):
    """JSON-ready matched demand manifest; every arrival is initially visible."""
    return [
        {
            "slot": car.trip.slot,
            "id": car.trip.id,
            "kind": car.trip.kind,
            "lane": car.lane,
            "arrival_step": 0,
            "position": car.s,
            "speed": car.speed,
        }
        for car in demand(seed)
    ]
