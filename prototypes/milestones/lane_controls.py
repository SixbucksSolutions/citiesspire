"""Immutable player controls and two-lane paths on the accepted road network.

Lane 1 is beside the median, lane 2 beside the curb. Geometry independently
extends first_network's sampled carriageways; no upstream model code is used.
"""

from dataclasses import dataclass, replace
from functools import lru_cache

import first_network as network

ARMS = ("bridge", "us101", "i280")
MOVEMENTS = (
    "us101",
    "i280",
    "to_us101",
    "to_i280",
    "us101_i280",
    "i280_us101",
)
CONTROL = ("priority", "yield", "stop")
_ENDS = (
    ("us101", "bridge"),
    ("i280", "bridge"),
    ("bridge", "us101"),
    ("bridge", "i280"),
    ("us101", "i280"),
    ("i280", "us101"),
)
_INWARD = {"bridge": (0, 1), "us101": (0, -1), "i280": (1, 0)}


def endpoints(key):
    """Return the named approach and departure, excluding U-turns."""
    if key not in MOVEMENTS:
        raise ValueError("Unknown movement")
    return _ENDS[MOVEMENTS.index(key)]


def _lane(value, allow_off=False):
    if type(value) is not int or value not in ((0, 1, 2) if allow_off else (1, 2)):
        raise ValueError(
            "Choose lane 1 or 2" + (", or 0 to disable" if allow_off else "")
        )
    return value


@dataclass(frozen=True)
class Rules:
    """An edit is a new value; errors can be previewed before application."""

    connections: tuple = ((0, 2), (1, 0), (1, 0), (0, 2), (1, 0), (0, 2))
    controls: tuple = ("priority", "priority", "yield")

    def __post_init__(self):
        # Canonical tuples prevent callers from retaining mutable nested state.
        rows = tuple(tuple(row) for row in self.connections)
        controls = tuple(self.controls)
        if len(rows) != len(MOVEMENTS) or any(len(row) != 2 for row in rows):
            raise ValueError("Supply two incoming lanes for every movement")
        for row in rows:
            for value in row:
                _lane(value, allow_off=True)
        if len(controls) != len(ARMS) or any(c not in CONTROL for c in controls):
            raise ValueError("Supply priority, yield or stop for every approach")
        object.__setattr__(self, "connections", rows)
        object.__setattr__(self, "controls", controls)

    def exit_lane(self, key, in_lane):
        endpoints(key)
        return self.connections[MOVEMENTS.index(key)][_lane(in_lane) - 1]

    def connect(self, key, in_lane, out_lane):
        endpoints(key)
        incoming = _lane(in_lane) - 1
        outgoing = _lane(out_lane, allow_off=True)
        rows = list(self.connections)
        row = list(rows[MOVEMENTS.index(key)])
        row[incoming] = outgoing
        rows[MOVEMENTS.index(key)] = tuple(row)
        return replace(self, connections=tuple(rows))

    def control(self, origin):
        if origin not in ARMS:
            raise ValueError("Unknown approach")
        return self.controls[ARMS.index(origin)]

    def set_control(self, origin, value):
        self.control(origin)
        if value not in CONTROL:
            raise ValueError("Choose priority, yield or stop")
        values = list(self.controls)
        values[ARMS.index(origin)] = value
        return replace(self, controls=tuple(values))

    def errors(self):
        result = []
        for key, (left, right) in zip(MOVEMENTS, self.connections, strict=True):
            if left and right and left >= right:
                kind = "converge" if left == right else "cross"
                result.append(
                    f"{key}: incoming lanes {kind}; choose distinct ordered exits"
                )
        return tuple(result)

    def disconnected(self):
        return tuple(
            key
            for key, row in zip(MOVEMENTS, self.connections, strict=True)
            if row == (0, 0)
        )

    def snapshot(self):
        return {
            "connections": {
                key: list(row)
                for key, row in zip(MOVEMENTS, self.connections, strict=True)
            },
            "controls": dict(zip(ARMS, self.controls, strict=True)),
        }

    def paths(self, key, in_lane, hub):
        outgoing = self.exit_lane(key, in_lane)
        if not outgoing:
            raise ValueError("This incoming lane has no connection for the movement")
        return _paths(key, in_lane, outgoing, tuple(hub))

    def point(self, key, in_lane, hub, s):
        entry, box, departure = self.paths(key, in_lane, hub)
        if s <= entry.length:
            return entry.at(s)
        if s <= entry.length + box.length:
            return box.at(s - entry.length)
        return departure.at(s - entry.length - box.length)


@lru_cache(maxsize=128)
def _carriageway(origin, lane, hub, incoming):
    points = network.road(origin, hub)
    if incoming == (origin == "bridge"):
        points = tuple(reversed(points))
    amount = 4 + 8 * (lane - 1)
    points = list(network.offset(points, amount))
    dx, dy = _INWARD[origin]
    if not incoming:
        dx, dy = -dx, -dy
    x, y = hub
    ix, iy = _INWARD[origin]
    edge = (x - ix * network.HALF_BOX, y - iy * network.HALF_BOX)
    points[-1 if incoming else 0] = (edge[0] - dy * amount, edge[1] + dx * amount)
    return network.Path(tuple(points))


@lru_cache(maxsize=128)
def _paths(key, incoming, outgoing, hub):
    if len(hub) != 2 or not network.in_zone(hub):
        raise ValueError("Place the junction in the marked area")
    origin, destination = endpoints(key)
    entry = _carriageway(origin, incoming, hub, True)
    departure = _carriageway(destination, outgoing, hub, False)
    a, d = entry.points[-1], departure.points[0]
    ix, iy = _INWARD[origin]
    ox, oy = _INWARD[destination]
    b = (a[0] + ix * 24, a[1] + iy * 24)
    c = (d[0] + ox * 24, d[1] + oy * 24)
    box = network.Path(network.curve(a, b, c, d, steps=48))
    return entry, box, departure


def change_path(hub, source_lane, target_lane):
    """Bridge approach with an eased lane change completed before the junction.

    The full source road remains unchanged until 100 map units before entry.
    A quintic blend finishes at 45 units, then retains the exact target polyline.
    Consumers advance by this Path's arc length, including the lateral motion.
    Place an existing car by its source-road distance (for example source length
    minus 120), since the changed path has a different total remaining length.
    """
    _lane(source_lane)
    _lane(target_lane)
    hub = tuple(hub)
    if len(hub) != 2 or not network.in_zone(hub):
        raise ValueError("Place the junction in the marked area")
    return _change_path(hub, source_lane, target_lane)


@lru_cache(maxsize=128)
def _change_path(hub, source_lane, target_lane):
    source = _carriageway("bridge", source_lane, hub, True)
    target = _carriageway("bridge", target_lane, hub, True)
    if source_lane == target_lane:
        return source
    start, finish = 100.0, 45.0
    points = [
        point
        for point, distance in zip(source.points, source.distances, strict=True)
        if distance < source.length - start
    ]
    # Sub-unit samples retain the easing shape while all lengths remain actual
    # polyline arc lengths. Quintic easing has zero first/second endpoint slopes.
    for step in range(111):
        u = step / 110
        remaining = start - (start - finish) * u
        weight = u**3 * (10 - 15 * u + 6 * u * u)
        a = source.at(source.length - remaining)
        b = target.at(target.length - remaining)
        points.append(tuple(x + weight * (y - x) for x, y in zip(a, b, strict=True)))
    points.extend(
        point
        for point, distance in zip(target.points, target.distances, strict=True)
        if distance > target.length - finish
    )
    return network.Path(tuple(points))
