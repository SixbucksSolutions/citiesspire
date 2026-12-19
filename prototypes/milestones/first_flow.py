"""Fixed-step regional traffic on legal player-built lane connections.

Positions are front-bumper distances along each route in map pixels. The one
conflict area stays reserved until the owner's rear clears. Downstream space
is measured in shared exit coordinates, independently of approach geometry.
"""

from dataclasses import dataclass
from math import ceil, inf, nextafter, sqrt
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


def departure_front(edge, length):
    """Use one reachable front-bumper threshold for motion and departure."""
    front = edge + length
    # Adding a body length can round down. Never release a rear still inside
    # the map, even when the sum crosses a floating-point binade boundary.
    return nextafter(front, inf) if front - length < edge else front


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


def demand(seed, *, two_way=False):
    """Identified arrivals stay identical when routes are disconnected/edited."""
    rng = Random(seed)
    if two_way:
        movements = ("us101", "i280", "to_us101", "to_i280")
        return [
            {
                "slot": slot,
                "id": vehicle_id(seed, slot),
                "route": movements[slot % 4],
                "origin": movements[slot % 4] if slot % 4 < 2 else "bridge",
                "destination": "bridge" if slot % 4 < 2 else movements[slot % 4][3:],
                "direction": "north" if slot % 4 < 2 else "south",
                "kind": "car" if (slot // 4) % 2 == 0 else "truck",
                "arrival": 0 if slot < 8 else 2 + (slot - 8) * 2 + rng.randrange(2),
            }
            for slot in range(24)
        ]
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
    stopped_at: int | None = None
    stop_recorded: bool = False

    def request_lane(self, target, owner):
        """An active connection reservation rejects a new lane instruction."""
        if owner == self.trip["slot"]:
            return False
        self.lane = target
        return True

    @property
    def length(self):
        return LENGTHS[self.trip["kind"]]


def iter_frames(
    seed,
    routes,
    *,
    blocked=True,
    two_way=False,
    _lane=None,
    incoming=None,
    signal=None,
    ticks=TICKS,
    tick_snapshots=False,
    measure=False,
    reserve_exit=None,
):
    """Return initial state and every substep; missing routes are unserved.

    ``tick_snapshots`` captures full state only on tick boundaries and omits
    capture-derived historical approach/stop/spillback/peak counters. Intermediate
    samples contain only events and departures. Physical motion is unchanged.
    An optional reserve_exit(step, trip) may reserve downstream storage.
    It runs only when a vehicle would otherwise enter the junction.

    ``routes`` maps legal movements to (approach, conflict, exit) lengths.
    With ``two_way``, ``to_us101`` and ``to_i280`` depart the shared bridge
    approach for separate exits; forward routes share the bridge exit.
    Missing movements remain unserved, with no route through Away. The
    first 12 px cannot hold even a car plus its gap. One space opens at
    RELEASE_TICK, then the whole exit opens at OPEN_TICK. Unfinished
    includes future demand. Late guidance requests empty lane 2 while
    the rear is still inside the box and the connection remains locked.
    """
    allowed = {"us101", "i280", "to_us101", "to_i280"} if two_way else {"us101", "i280"}
    if _lane is None and set(routes) - allowed:
        raise ValueError("Unknown regional gateway")
    for lengths in routes.values():
        if len(lengths) != 3 or any(not (0 < x < float("inf")) for x in lengths):
            raise ValueError("Route lengths must be finite and positive")
        if lengths[0] < 40 or lengths[2] < 40:
            raise ValueError("Approach and exit must hold a whole truck")
    if (
        _lane is None
        and two_way
        and {"to_us101", "to_i280"} <= routes.keys()
        and routes["to_us101"][0] != routes["to_i280"][0]
    ):
        raise ValueError("Shared bridge approach lengths must match")

    def route(trip):
        return trip["_path"] if _lane else trip["route"] if two_way else trip["origin"]

    def destination(trip):
        dest = trip["destination"] if two_way else "bridge"
        return (dest, trip["out_lane"]) if _lane else dest

    def group(trip):
        return f"{trip['direction']}_{trip['kind']}"

    trips = _lane["trips"] if _lane else demand(seed, two_way=two_way)

    def approach_lane(trip):
        return (trip["origin"], trip.get("in_lane", 1))

    def shares_approach(a, b):
        return a["origin"] == b["origin"] and (
            a.get("in_lane", 1) == b.get("in_lane", 1)
            or a.get("_changing", False)
            or b.get("_changing", False)
        )

    def bridge_exit(trip):
        return trip.get("destination", "bridge") == "bridge"

    pending = [trip for trip in trips if route(trip) in routes]
    unserved = len(trips) - len(pending)
    bodies = []
    completed = cars = trucks = locked = 0
    missed = stops = yields = spill_steps = wrong_departures = 0
    decided = set()
    stopped_steps = 0
    owner = None
    departures = []
    waits = {
        f"{direction}_{kind}": 0
        for direction in (("north", "south", "cross") if _lane else ("north", "south"))
        for kind in LENGTHS
    }
    peaks = dict.fromkeys(waits, 0)
    peak = 0
    finished = set()
    approach_waits = dict.fromkeys(("us101", "bridge", "i280"), 0)
    approach_stops = dict.fromkeys(approach_waits, 0)
    approach_spills = dict.fromkeys(approach_waits, 0)
    previously_stopped = set()

    # Initial staged traffic gives both approaches visible contenders at tick 0.
    for origin in sorted({approach_lane(trip) for trip in pending}):
        staged = [
            trip
            for trip in pending
            if approach_lane(trip) == origin and trip["arrival"] == 0
        ][:2]
        if not staged:
            continue
        lengths = routes[route(staged[0])]
        front = lengths[0] - 1.0
        for trip in staged:
            if _lane and trip["origin"] == "bridge" and trip["slot"] != 2:
                continue
            bodies.append(Body(trip, front, lane=trip.get("in_lane", 1)))
            front -= LENGTHS[trip["kind"]] + GAP
            pending.remove(trip)

    if _lane:
        bridge = [
            trip
            for trip in pending
            if trip["origin"] == "bridge" and trip["arrival"] == 0
        ]
        for index, trip in enumerate(
            sorted(bridge, key=lambda t: (t["slot"] != 3, t["slot"]))
        ):
            distance = 120 if trip["slot"] == 3 else 200 + index * 30
            bodies.append(
                Body(
                    trip,
                    trip.get("_stage_front", routes[route(trip)][0] - distance),
                    lane=trip.get("change_from", trip.get("in_lane", 1)),
                )
            )
            pending.remove(trip)

    def exit_start(body):
        approach, box, _ = routes[route(body.trip)]
        return approach + box

    def spill_queues():
        """Yield the stopped members of each queue reaching the detector."""
        seen = set()
        for body in bodies:
            arm = approach_lane(body.trip)
            line = routes[route(body.trip)][0]
            # Maneuvers sharing a lane may have different approach lengths.
            if (arm, line) in seen:
                continue
            seen.add((arm, line))
            queue = sorted(
                (
                    b
                    for b in bodies
                    if approach_lane(b.trip) == arm and b.speed == 0 and b.front <= line
                ),
                key=lambda b: -b.front,
            )
            if not queue or line - queue[0].front > 1e-7:
                continue
            contiguous = [queue[0]]
            for follower in queue[1:]:
                tail = contiguous[-1]
                if tail.front - tail.length - follower.front > GAP + 1e-7:
                    break
                contiguous.append(follower)
            tail = contiguous[-1]
            if tail.front - tail.length <= line - 45:
                yield contiguous

    def capture(step, events, queues):
        nonlocal peak, spill_steps, previously_stopped
        spilling_origins = {q[0].trip["origin"] for q in queues}
        spilling = bool(spilling_origins)
        if step and spilling:
            spill_steps += 1
        queued_trips = [trip for trip in pending if trip["arrival"] * STEPS <= step]
        queued_trips += [body.trip for body in bodies if body.speed == 0]
        approaches = {}
        if signal is not None and not tick_snapshots:
            stopped_now = {trip["slot"] for trip in queued_trips}
            for origin in approach_waits:
                members = [trip for trip in trips if trip["origin"] == origin]
                stopped_members = {
                    trip["slot"] for trip in queued_trips if trip["origin"] == origin
                }
                if step:
                    approach_waits[origin] += len(stopped_members)
                    approach_stops[origin] += len(stopped_members - previously_stopped)
                    approach_spills[origin] += origin in spilling_origins
                approaches[origin] = {
                    "waiting": approach_waits[origin] / STEPS,
                    "stops": approach_stops[origin],
                    "spillback": approach_spills[origin] / STEPS,
                    "queued": len(stopped_members),
                    "completed": sum(t["slot"] in finished for t in members),
                    "requested": len(members),
                    "unfinished": sum(
                        route(t) in routes and t["slot"] not in finished
                        for t in members
                    ),
                    "unserved": sum(route(t) not in routes for t in members),
                    "spilling": origin in spilling_origins,
                }
            if step:
                previously_stopped = stopped_now
        peak = max(peak, len(queued_trips))
        groups = {}
        if two_way and not tick_snapshots:
            for key, waiting_steps in waits.items():
                members = [trip for trip in trips if group(trip) == key]
                queued = sum(group(trip) == key for trip in queued_trips)
                peaks[key] = max(peaks[key], queued)
                groups[key] = {
                    "requested": len(members),
                    "completed": sum(trip["slot"] in finished for trip in members),
                    "unfinished": sum(
                        route(trip) in routes and trip["slot"] not in finished
                        for trip in members
                    ),
                    "unserved": sum(route(trip) not in routes for trip in members),
                    "queued": queued,
                    "peak": peaks[key],
                    "waiting": waiting_steps / STEPS,
                }
        barrier = blocked and step < RELEASE_TICK * STEPS
        return {
            **({"approaches": approaches} if signal is not None else {}),
            "tick": step // STEPS,
            "substep": step % STEPS,
            "blocked": barrier,
            "one_space": blocked and RELEASE_TICK * STEPS <= step < OPEN_TICK * STEPS,
            "vehicles": [
                dict(
                    {k: v for k, v in body.trip.items() if not k.startswith("_")},
                    front=body.front,
                    rear=body.front - body.length,
                    length=body.length,
                    speed=body.speed,
                    lane=body.lane,
                    reserved=body.trip["slot"] == owner,
                    **(
                        {
                            "changing": bool(body.trip.get("_changing")),
                            "occupied_lanes": [1, 2]
                            if body.trip.get("_changing")
                            else [body.lane],
                        }
                        if _lane
                        else {}
                    ),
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
            "departures": departures,
            "owner": owner,
            "requested": len(trips),
            **({"groups": groups, "peak": peak} if two_way else {}),
            **(
                {
                    "missed": missed,
                    "stops": stops,
                    "yields": yields / STEPS,
                    "successful": completed - wrong_departures,
                    "spillback": spill_steps / STEPS,
                    "spilling": spilling,
                }
                if _lane
                else {}
            ),
        }

    def snapshot(step, events):
        observations = {}
        queues = (
            list(spill_queues()) if _lane and (measure or not tick_snapshots) else []
        )
        if measure:
            stopped_ids = {b.trip["id"] for b in bodies if b.speed == 0}
            stopped_ids.update(t["id"] for t in pending if t["arrival"] * STEPS <= step)
            exposed = {b.trip["id"] for q in queues for b in q}
            observations = {
                "stopped_ids": sorted(stopped_ids),
                "spill_ids": sorted(exposed),
            }
        if tick_snapshots and step % STEPS:
            return {"departures": departures, "events": events, **observations}
        sample = capture(step, events, queues)
        sample.update(observations)
        if tick_snapshots:
            # These counters need the intermediate movement samples.
            for key in (
                "approaches",
                "groups",
                "peak",
                "spillback",
                "spilling",
                "stops",
            ):
                sample.pop(key, None)
        return sample

    yield snapshot(0, [])
    for step in range(1, ticks * STEPS + 1):
        if incoming:
            trips.extend(incoming)
            pending.extend(incoming)
            incoming.clear()
        departures = []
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
            upstream = [body for body in bodies if shares_approach(body.trip, trip)]
            if any(
                body.front - body.length < LENGTHS[trip["kind"]] + GAP
                for body in upstream
            ):
                continue
            bodies.append(
                Body(trip, LENGTHS[trip["kind"]], lane=trip.get("in_lane", 1))
            )
            pending.remove(trip)

        # Downstream first: all subsequent entrants see committed occupancy.
        ordered = sorted(
            bodies,
            key=lambda body: (
                0 if body.entered else 1,
                -(body.front - exit_start(body))
                if body.entered
                else -(body.front - routes[route(body.trip)][0]),
                body.trip["slot"],
            ),
        )
        for body in ordered:
            approach, box, exit_length = routes[route(body.trip)]
            boundary = approach + box
            slot = body.trip["slot"]
            finish = departure_front(boundary + exit_length, body.length)
            limit = finish
            storage = (
                12.0 if barrier else LENGTHS["truck"] + GAP if single else exit_length
            )
            if (barrier or single) and bridge_exit(body.trip):
                limit = min(limit, boundary + storage - GAP)
            for other in bodies:
                if other is body:
                    continue
                if _lane:
                    other_progress = other.front - routes[route(other.trip)][0]
                    progress = body.front - approach
                    if (
                        shares_approach(other.trip, body.trip)
                        and other_progress > progress
                        and (
                            route(other.trip) == route(body.trip)
                            or other_progress - other.length <= 0
                        )
                    ):
                        limit = min(
                            limit, approach + other_progress - other.length - GAP
                        )
                else:
                    if (
                        approach_lane(other.trip) == approach_lane(body.trip)
                        and (
                            route(other.trip) == route(body.trip)
                            or other.front - other.length <= approach
                        )
                        and other.front > body.front
                    ):
                        limit = min(limit, other.front - other.length - GAP)
                # Movements to the same destination share its exit lane.
                other_exit = other.front - exit_start(other)
                own_exit = body.front - boundary
                if (
                    destination(other.trip) == destination(body.trip)
                    and other_exit >= 0
                    and other_exit > own_exit
                ):
                    limit = min(limit, boundary + other_exit - other.length - GAP)

            if (
                _lane
                and not body.entered
                and slot not in decided
                and body.front >= approach - 8
            ):
                decided.add(slot)
                if body.trip.get("_late") and not _lane["rules"].exit_lane(
                    body.trip["requested_route"], body.trip["in_lane"]
                ):
                    missed += 1
                    body.trip["missed"] = True
                    events.append(
                        f"{slot}: missed requested turn; legal connection retained"
                    )
                else:
                    if body.trip.get("_late"):
                        body.trip["route"] = body.trip["requested_route"]
                        body.trip["destination"] = body.trip["requested_destination"]
                        body.trip["out_lane"] = _lane["rules"].exit_lane(
                            body.trip["route"], body.trip["in_lane"]
                        )
                        body.trip["_path"] = (body.trip["route"], body.trip["in_lane"])
                        approach, box, exit_length = routes[route(body.trip)]
                        boundary = approach + box
                        finish = departure_front(boundary + exit_length, body.length)
                        # Advice changes a connection on the same physical entry lane.
                        # Recompute downstream bounds on the next committed substep;
                        # this one is constrained strictly upstream of the stop line.
                        limit = min(limit, approach)
                    events.append(f"{slot}: approach connection committed")
            control = (
                _lane["rules"].control(body.trip["origin"]) if _lane else "priority"
            )
            stop_ready = True
            if control == "stop" and not body.entered:
                if (
                    body.front >= approach - 1e-8
                    and body.speed == 0
                    and body.stopped_at is None
                ):
                    body.stopped_at = step
                stop_ready = (
                    body.stopped_at is not None and step - body.stopped_at >= STEPS
                )
                if stop_ready and not body.stop_recorded:
                    stops += 1
                    body.stop_recorded = True
            priority_wait = False
            if (
                _lane
                and control != "priority"
                and not body.entered
                and owner is None
                and stop_ready
            ):
                for other in bodies:
                    if other is body or other.entered:
                        continue
                    if signal is not None and not signal(step, other.trip["origin"]):
                        continue
                    if _lane["rules"].control(other.trip["origin"]) != "priority":
                        continue
                    if other.front < routes[route(other.trip)][0] - 1:
                        continue
                    other_storage = (
                        storage
                        if bridge_exit(other.trip)
                        else routes[route(other.trip)][2]
                    )
                    for downstream in bodies:
                        if downstream is other:
                            continue
                        if destination(downstream.trip) == destination(
                            other.trip
                        ) and downstream.front >= exit_start(downstream):
                            other_storage = min(
                                other_storage,
                                downstream.front
                                - downstream.length
                                - exit_start(downstream),
                            )
                    if other_storage >= other.length + GAP:
                        priority_wait = True
                        break
            speed = min(
                TOP_SPEED[body.trip["kind"]],
                body.speed + ACCELERATION[body.trip["kind"]] / STEPS,
            )
            room = max(0.0, limit - body.front)
            speed = min(speed, safe_speed(room))
            travel = min(speed / STEPS, room)
            if not body.entered and body.front + travel > approach:
                free_exit = storage if bridge_exit(body.trip) else exit_length
                for other in bodies:
                    other_exit_rear = other.front - other.length - exit_start(other)
                    if destination(other.trip) == destination(
                        body.trip
                    ) and other.front >= exit_start(other):
                        free_exit = min(free_exit, other_exit_rear)
                if priority_wait and free_exit >= body.length + GAP:
                    yields += 1
                if (
                    owner is None
                    and free_exit >= body.length + GAP
                    and stop_ready
                    and not priority_wait
                    and (signal is None or signal(step, body.trip["origin"]))
                    and (reserve_exit is None or reserve_exit(step, body.trip))
                ):
                    owner = slot
                    body.entered = True
                    events.append(
                        f"{slot}: reserved lane {body.trip.get('out_lane', 1)}"
                    )
            # Until entry succeeds we can still lose the slot to the other
            # approach. Remain able to stop before entering on every step.
            if not body.entered:
                distance = max(0.0, approach - body.front)
                travel = min(travel, distance, safe_speed(distance) / STEPS)
            body.front += travel
            if body.trip.get("_changing") and body.front - body.length >= approach - 45:
                body.trip["_changing"] = False
                body.lane = body.trip["in_lane"]
                events.append(f"{slot}: approach lane change rear cleared")
            body.speed = travel * STEPS
            if owner == slot:
                if body.front - body.length > boundary:
                    owner = None
                    if _lane:
                        body.lane = body.trip["out_lane"]
                    events.append(f"{slot}: rear cleared; lane guidance unlocked")
                elif _lane is None and body.front > boundary and not body.guided:
                    body.guided = True
                    if not body.request_lane(2, owner):
                        locked += 1
                        events.append(
                            f"{slot}: late lane 2 guidance denied through rear clearance"
                        )
            if travel == 0:
                stopped_steps += 1
                if two_way:
                    waits[group(body.trip)] += 1
            if body.front >= finish:
                departures.append(
                    {
                        "id": body.trip["id"],
                        "slot": slot,
                        "rear": body.front - body.length,
                    }
                )
                bodies.remove(body)
                completed += 1
                wrong_departures += bool(body.trip.get("missed"))
                finished.add(slot)
                if body.trip["kind"] == "car":
                    cars += 1
                else:
                    trucks += 1
        stopped_steps += sum(trip["arrival"] * STEPS <= step for trip in pending)
        if two_way:
            for trip in pending:
                if trip["arrival"] * STEPS <= step:
                    waits[group(trip)] += 1
        yield snapshot(step, events)


def simulate(seed, routes, *, blocked=True, two_way=False, _lane=None):
    """Collect the streaming engine for existing replay consumers."""
    return list(
        iter_frames(seed, routes, blocked=blocked, two_way=two_way, _lane=_lane)
    )
