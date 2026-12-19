"""Fixed-step regional traffic on legal player-built lane connections.

Positions are front-bumper distances along each route in map pixels. The one
conflict area stays reserved until the owner's rear clears. Downstream space
is measured in shared exit coordinates, independently of approach geometry.
"""

from dataclasses import dataclass
from math import ceil, sqrt
from random import Random

from turn import vehicle_id

STEPS = 12
TICKS = 90
RELEASE_TICK = 18
OPEN_TICK = 23
GAP = 5.0
LENGTHS = {"car": 10.0, "truck": 17.0}
TOP_SPEED = {"car": 70.0, "truck": 48.0}
ACCELERATION = {"car": 35.0, "truck": 18.0}
BRAKING = 80.0


def safe_speed(room):
    """Fastest speed whose discrete braking sequence fits the available room.

    With n moving steps and decrement b, the sum of speeds is
    n * speed - b * n * (n - 1) / 2. Invert the triangular distance
    thresholds to find n, including the substep about to be taken.
    """
    if room <= 0:
        return 0.0
    b = BRAKING / STEPS
    n = max(1, ceil((sqrt(1 + 8 * room * STEPS / b) - 1) / 2))
    return room * STEPS / n + b * (n - 1) / 2


def demand(seed):
    """Identified arrivals stay identical when routes are disconnected/edited."""
    rng = Random(seed)
    return [
        {
            "slot": slot,
            "id": vehicle_id(seed, slot),
            "origin": "us101" if slot % 2 == 0 else "i280",
            "kind": "car" if slot % 4 < 2 else "truck",
            "arrival": 0 if slot < 4 else 2 + (slot - 4) * 2 + rng.randrange(2),
        }
        for slot in range(20)
    ]


@dataclass
class Body:
    trip: dict
    front: float
    speed: float = 0.0
    entered: bool = False
    guided: bool = False
    lane: int = 1

    def request_lane(self, target, owner):
        """An active connection reservation rejects a new lane instruction."""
        if owner == self.trip["slot"]:
            return False
        self.lane = target
        return True

    @property
    def length(self):
        return LENGTHS[self.trip["kind"]]


def simulate(seed, routes, *, blocked=True):
    """Return initial state and every substep; missing routes are unserved.

    ``routes`` maps legal origins to (approach, conflict, exit) lengths. The
    first 12 px cannot hold even a car plus its gap. One space opens at
    RELEASE_TICK, then the whole exit opens at OPEN_TICK. Unfinished
    includes future demand. Late guidance requests empty lane 2 while
    the rear is still inside the box and the connection remains locked.
    """
    if set(routes) - {"us101", "i280"}:
        raise ValueError("Unknown regional gateway")
    for lengths in routes.values():
        if len(lengths) != 3 or any(not (0 < x < float("inf")) for x in lengths):
            raise ValueError("Route lengths must be finite and positive")
        if lengths[0] < 40 or lengths[2] < 40:
            raise ValueError("Approach and exit must hold a whole truck")
    trips = demand(seed)
    pending = [trip for trip in trips if trip["origin"] in routes]
    unserved = len(trips) - len(pending)
    bodies = []
    completed = cars = trucks = locked = 0
    stopped_steps = 0
    owner = None
    frames = []

    # Initial staged traffic gives both approaches visible contenders at tick 0.
    for origin in sorted(routes):
        lengths = routes[origin]
        staged = [trip for trip in pending if trip["origin"] == origin][:2]
        front = lengths[0] - 1.0
        for trip in staged:
            bodies.append(Body(trip, front))
            front -= LENGTHS[trip["kind"]] + GAP
            pending.remove(trip)

    def exit_start(body):
        approach, box, _ = routes[body.trip["origin"]]
        return approach + box

    def capture(step, events):
        barrier = blocked and step < RELEASE_TICK * STEPS
        frames.append(
            {
                "tick": step // STEPS,
                "substep": step % STEPS,
                "blocked": barrier,
                "one_space": blocked
                and RELEASE_TICK * STEPS <= step < OPEN_TICK * STEPS,
                "vehicles": [
                    dict(
                        body.trip,
                        front=body.front,
                        rear=body.front - body.length,
                        length=body.length,
                        speed=body.speed,
                        lane=body.lane,
                        reserved=body.trip["slot"] == owner,
                    )
                    for body in sorted(bodies, key=lambda item: item.trip["slot"])
                ],
                "completed": completed,
                "unfinished": len(bodies) + len(pending),
                "unserved": unserved,
                "queued": sum(trip["arrival"] * STEPS <= step for trip in pending)
                + sum(body.speed == 0 for body in bodies),
                "pending": sum(trip["arrival"] * STEPS <= step for trip in pending),
                "future": sum(trip["arrival"] * STEPS > step for trip in pending),
                "waiting": stopped_steps / STEPS,
                "cars": cars,
                "trucks": trucks,
                "locked": locked,
                "events": events,
                "owner": owner,
                "requested": len(trips),
            }
        )

    capture(0, [])
    for step in range(1, TICKS * STEPS + 1):
        events = []
        barrier = blocked and step < RELEASE_TICK * STEPS
        single = blocked and RELEASE_TICK * STEPS <= step < OPEN_TICK * STEPS
        if blocked and step == RELEASE_TICK * STEPS:
            events.append("One exit space opened")
        if blocked and step == OPEN_TICK * STEPS:
            events.append("Exit fully open")
        for trip in pending[:]:
            if trip["arrival"] * STEPS > step:
                continue
            upstream = [
                body for body in bodies if body.trip["origin"] == trip["origin"]
            ]
            if any(
                body.front - body.length < LENGTHS[trip["kind"]] + GAP
                for body in upstream
            ):
                continue
            bodies.append(Body(trip, LENGTHS[trip["kind"]]))
            pending.remove(trip)

        # Downstream first: all subsequent entrants see committed occupancy.
        ordered = sorted(
            bodies,
            key=lambda body: (
                0 if body.entered else 1,
                -(body.front - exit_start(body))
                if body.entered
                else -(body.front - routes[body.trip["origin"]][0]),
                body.trip["slot"],
            ),
        )
        for body in ordered:
            approach, box, exit_length = routes[body.trip["origin"]]
            boundary = approach + box
            slot = body.trip["slot"]
            limit = boundary + exit_length + body.length
            storage = (
                12.0 if barrier else LENGTHS["truck"] + GAP if single else exit_length
            )
            if barrier or single:
                limit = min(limit, boundary + storage - GAP)
            for other in bodies:
                if other is body:
                    continue
                if (
                    other.trip["origin"] == body.trip["origin"]
                    and other.front > body.front
                ):
                    limit = min(limit, other.front - other.length - GAP)
                # Once fronts enter the exit, both routes share lane 1.
                other_exit = other.front - exit_start(other)
                own_exit = body.front - boundary
                if other_exit >= 0 and other_exit > own_exit:
                    limit = min(limit, boundary + other_exit - other.length - GAP)

            speed = min(
                TOP_SPEED[body.trip["kind"]],
                body.speed + ACCELERATION[body.trip["kind"]] / STEPS,
            )
            room = max(0.0, limit - body.front)
            speed = min(speed, safe_speed(room))
            travel = min(speed / STEPS, room)
            if not body.entered and body.front + travel > approach:
                free_exit = storage
                for other in bodies:
                    other_exit_rear = other.front - other.length - exit_start(other)
                    if other.front >= exit_start(other):
                        free_exit = min(free_exit, other_exit_rear)
                if owner is None and free_exit >= body.length + GAP:
                    owner = slot
                    body.entered = True
                    events.append(f"{slot}: reserved lane 1")
            # Until entry succeeds we can still lose the slot to the other
            # approach. Remain able to stop before entering on every step.
            if not body.entered:
                distance = max(0.0, approach - body.front)
                travel = min(travel, distance, safe_speed(distance) / STEPS)
            body.front += travel
            body.speed = travel * STEPS
            if owner == slot:
                if body.front - body.length > boundary:
                    owner = None
                    events.append(f"{slot}: rear cleared; lane guidance unlocked")
                elif body.front > boundary and not body.guided:
                    body.guided = True
                    if not body.request_lane(2, owner):
                        locked += 1
                        events.append(
                            f"{slot}: late lane 2 guidance denied through rear clearance"
                        )
            if travel == 0:
                stopped_steps += 1
            if body.front - body.length >= boundary + exit_length:
                bodies.remove(body)
                completed += 1
                if body.trip["kind"] == "car":
                    cars += 1
                else:
                    trucks += 1
        stopped_steps += sum(trip["arrival"] * STEPS <= step for trip in pending)
        capture(step, events)
    return frames
