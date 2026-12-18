"""Deterministic, single-file traffic on the Bay Bridge schematic.

Distances are integer map pixels. Movement uses twelve fixed substeps per
city tick, independent of the frame rate. A nose may cross a link boundary
while its tail still occupies the previous road.
"""

from collections import deque
from dataclasses import dataclass

from corridor import LENGTHS
from turn import APPROACHES, Vehicle

STEPS = 12
GAP = 5
ROUTES = ("surface", "freeway")


@dataclass(frozen=True)
class Profile:
    length: int
    top_speed: int
    acceleration: int
    braking: int


PROFILES = {
    "car": Profile(10, 11, 3, 3),
    "truck": Profile(17, 8, 1, 2),
}
STOP_LINE = max(profile.length for profile in PROFILES.values()) + GAP


@dataclass(frozen=True)
class Body:
    trip: Vehicle
    front: int
    speed: int
    entering_from: str | None = None

    @property
    def rear(self):
        return self.front - PROFILES[self.trip.kind].length

    def move(self, limit, road):
        """Brake for the leader or stop line. Clamp travel to free space."""
        profile = PROFILES[self.trip.kind]
        room = max(0, limit - self.front)
        top = min(profile.top_speed, 6) if road == "surface" else profile.top_speed
        speed = min(top, self.speed + profile.acceleration)
        # Leave enough room to brake to a stop in subsequent substeps.
        while speed > 1 and sum(range(speed, 0, -profile.braking)) > room:
            speed -= 1
        speed = min(room, speed)
        return Body(self.trip, self.front + speed, speed, self.entering_from)


@dataclass(frozen=True)
class Sample:
    bodies: dict[int, tuple[str, Body]]
    outside: int
    departures: tuple[Vehicle, ...]

    @property
    def queued(self):
        return self.outside + sum(body.speed == 0 for _, body in self.bodies.values())


def choose_route(lanes, routes, kind):
    """Estimate travel time from free-flow speed and traffic already on each link."""

    def cost(road):
        speed = 6 if road == "surface" else PROFILES[kind].top_speed
        return LENGTHS[road] // speed + len(lanes[road]) * (STEPS // 2)

    return min(routes, key=cost)


class TrafficFlow:
    """Occupancy is ordered from the front of each road to its entrance."""

    def __init__(self):
        self.lanes = {road: [] for road in LENGTHS}
        self.frames = []

    def _tail(self, road):
        lane = self.lanes[road]
        return lane[-1].rear if lane else LENGTHS[road]

    def _advance(self, road, limit):
        lane = self.lanes[road]
        for index, body in enumerate(lane):
            moved = body.move(limit, road)
            lane[index] = moved
            limit = moved.rear - GAP

    def _junction(self, sources, destinations, select):
        """Grant one approach the shared junction until it clears the merge."""
        candidates = []
        committed = None
        for road in sources:
            if not self.lanes[road]:
                continue
            head = self.lanes[road][0]
            remaining = LENGTHS[road] - head.front
            if remaining < STOP_LINE:
                committed = head.trip
            if remaining <= STOP_LINE + PROFILES[head.trip.kind].top_speed:
                candidates.append(head.trip)

        winner = None
        target = None
        # A departing vehicle's tail can block *both* approaches at the fork.
        if candidates and min(self._tail(d) for d in destinations) >= GAP:
            winner = committed or select(tuple(sorted(candidates)))[0]
            target = choose_route(self.lanes, destinations, winner.kind)

        for road in sources:
            lane = self.lanes[road]
            if not lane:
                continue
            end = LENGTHS[road]
            if lane[0].trip != winner:
                self._advance(road, end - STOP_LINE)
                continue
            self._advance(road, end + self._tail(target) - GAP)
            if lane[0].front >= end:
                head = lane.pop(0)
                self.lanes[target].append(
                    Body(head.trip, head.front - end, head.speed, road)
                )

    def _admit(self, pending):
        for road, arrivals in pending.items():
            if arrivals:
                length = PROFILES[arrivals[0].kind].length
                if self._tail(road) >= length + GAP:
                    self.lanes[road].append(Body(arrivals.popleft(), length, 0))

    def advance(self, eligible, *, select, roads, capacity):
        """Return only vehicles leaving the far end of the bridge this tick."""
        routes = [
            road for road in ROUTES if ("junction", "bay_bridge", road) in roads.links
        ]
        if not routes:
            return ()
        present = {body.trip.id for lane in self.lanes.values() for body in lane}
        pending = {road: deque() for road in APPROACHES}
        for trip in eligible:
            if trip.id not in present:
                pending[trip.origin].append(trip)
        finished = []
        self.frames = [self.snapshot(pending, finished)]
        for substep in range(STEPS):
            # Model the downstream bottleneck as timed departure slots.
            can_exit = substep % (STEPS // capacity) == 0
            end = LENGTHS["bridge"]
            self._advance("bridge", end if can_exit else end - 1)
            bridge = self.lanes["bridge"]
            if bridge and bridge[0].front == end:
                finished.append(bridge.pop(0).trip)
            self._junction(routes, ("bridge",), select)
            self._junction(APPROACHES, routes, select)
            self._admit(pending)
            self.frames.append(self.snapshot(pending, finished))
        return tuple(finished)

    def snapshot(self, pending, finished):
        bodies = {
            body.trip.id: (road, body)
            for road, lane in self.lanes.items()
            for body in lane
        }
        return Sample(bodies, sum(map(len, pending.values())), tuple(finished))
