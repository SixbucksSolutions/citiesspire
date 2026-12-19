"""One editable three-arm junction on a fixed 960 by 768 peninsula.

Roads snap to named endpoints. A line crossing or a nearby vertex alone
cannot create a lane connection. Optional opposing lanes support return trips.
"""

from bisect import bisect_right
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import pairwise
from math import cos, dist, hypot, pi, sin

SOUTH = ("us101", "i280")
REVERSE = ("to_us101", "to_i280")
BRIDGE = "bridge"
HUB = "hub"
TIPS = {"us101": (668, 606), "i280": (422, 575), BRIDGE: (685, 239)}
NAMES = {"us101": "US-101", "i280": "I-280", BRIDGE: "Bay Bridge", HUB: "Junction"}
DEFAULT = (576, 424)
ZONE = (520, 352, 624, 488)
SNAP = 26
HALF_BOX = 30
LANE = 4


def curve(a, b, c, d, steps=24):
    """Cubic control points keep the last few meters aligned with the junction."""

    def at(u):
        v = 1 - u
        return tuple(
            v**3 * x + 3 * v * v * u * y + 3 * v * u * u * z + u**3 * w
            for x, y, z, w in zip(a, b, c, d, strict=True)
        )

    return tuple(at(i / steps) for i in range(steps + 1))


STUBS = {
    "us101": curve((645, 768), (623, 707), (668, 670), TIPS["us101"]),
    "i280": curve((443, 768), (448, 690), (422, 652), TIPS["i280"]),
    BRIDGE: curve(TIPS[BRIDGE], (685, 198), (756, 167), (785, 112))
    + curve((785, 112), (812, 62), (887, 101), (960, 95))[1:],
}


def offset(points, amount):
    """Offset a centerline to its right, retaining the shape of each bend."""
    result = []
    for i, (x, y) in enumerate(points):
        a, b = points[max(i - 1, 0)], points[min(i + 1, len(points) - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        k = amount / hypot(dx, dy)
        result.append((x - dy * k, y + dx * k))
    return tuple(result)


@dataclass(frozen=True)
class Path:
    points: tuple

    @cached_property
    def distances(self):
        result = [0.0]
        for a, b in pairwise(self.points):
            result.append(result[-1] + dist(a, b))
        return result

    @property
    def length(self):
        return self.distances[-1]

    def at(self, s):
        """Interpolate along the path, extrapolating off the map for departures."""
        i = min(len(self.points) - 2, max(0, bisect_right(self.distances, s) - 1))
        u = (s - self.distances[i]) / (self.distances[i + 1] - self.distances[i])
        (x, y), (a, b) = self.points[i : i + 2]
        return x + u * (a - x), y + u * (b - y)


def arm(key, hub):
    """The three carriageways end at distinct edges of the shared box."""
    x, y = hub
    a, b = TIPS[key]
    if key == "us101":
        return curve((a, b), (a, b - 48), (x, y + 80), (x, y + HALF_BOX))
    if key == "i280":
        return curve((a, b), (a, y + 52), (a + 14, y), (x - HALF_BOX, y))
    return curve((x, y - HALF_BOX), (x, y - 75), (a, b + 50), (a, b))


def road(key, hub):
    stub = STUBS[key]
    if not hub:
        return stub
    extension = arm(key, hub)
    return extension[:-1] + stub if key == BRIDGE else stub + extension[1:]


def connection(key, hub):
    x, y = hub
    if key == "us101":
        return ((x + LANE, y + HALF_BOX), (x + LANE, y - HALF_BOX))
    if key == "to_us101":
        return ((x - LANE, y - HALF_BOX), (x - LANE, y + HALF_BOX))
    if key == "to_i280":
        radius = HALF_BOX - LANE
        return tuple(
            (
                x - HALF_BOX + radius * cos(i * pi / 48),
                y - HALF_BOX + radius * sin(i * pi / 48),
            )
            for i in range(25)
        )
    if key != "i280":
        raise ValueError("Unknown turn")
    # Tangent quarter circle from the western approach to the same north lane.
    radius = HALF_BOX + LANE
    return tuple(
        (
            x - HALF_BOX + radius * sin(i * pi / 48),
            y - HALF_BOX + radius * cos(i * pi / 48),
        )
        for i in range(25)
    )


def lane(key, hub):
    points = list(offset(road(key, hub), LANE))
    # Use the exact tangent at the box edge, independent of curve sampling.
    if key == BRIDGE:
        points[0] = connection("us101", hub)[-1]
    else:
        points[-1] = connection(key, hub)[0]
    return tuple(points)


def opposing_lane(key, hub):
    """Right-hand lane for travel opposite the original northbound roads."""
    points = list(offset(tuple(reversed(road(key, hub))), LANE))
    if key == BRIDGE:
        points[-1] = connection("to_us101", hub)[0]
    else:
        points[0] = connection("to_" + key, hub)[-1]
    return tuple(points)


def route_arms(key):
    """Return the actual incoming and outgoing arms for a named movement."""
    if key in SOUTH:
        return key, BRIDGE
    if key in REVERSE:
        return BRIDGE, key.removeprefix("to_")
    raise ValueError("Unknown turn")


def in_zone(point):
    a, b, c, d = ZONE
    return a <= point[0] <= c and b <= point[1] <= d


def snap_position(point):
    return tuple(round(v / 8) * 8 for v in point)


@dataclass(frozen=True)
class Plan:
    hub: tuple | None = None
    arms: frozenset = frozenset()
    closed: frozenset = frozenset()
    two_way: bool = False

    def __post_init__(self):
        allowed = set(SOUTH) | (set(REVERSE) if self.two_way else set())
        if (
            not self.arms <= TIPS.keys()
            or not self.closed <= allowed
            or any(
                (key.removeprefix("to_") if key in REVERSE else key) not in self.arms
                for key in self.closed
            )
        ):
            raise ValueError("Unknown road or turn")
        if bool(self.arms) != (self.hub is not None) or (
            self.hub and not in_zone(self.hub)
        ):
            raise ValueError("Place the junction in the marked area")

    def snapshot(self):
        return {
            "hub": self.hub,
            "arms": sorted(self.arms),
            "closed": sorted(self.closed),
            "two_way": self.two_way,
        }

    def snap(self, point):
        if self.hub and dist(point, self.hub) <= SNAP:
            return HUB
        return next(
            (key for key, tip in TIPS.items() if dist(point, tip) <= SNAP), None
        )

    def draw(self, start, point):
        """Click two endpoints, or place/move a junction in the marked area."""
        if start not in TIPS and not (start == HUB and self.hub):
            raise ValueError("Start on a road endpoint")
        end = self.snap(point)
        if start == end:
            raise ValueError("Choose a different endpoint")
        if not end and not in_zone(point):
            raise ValueError("Choose a marked endpoint or the build area")
        if not end and self.hub and start != HUB:
            raise ValueError("Snap this road to the existing junction")
        hub = (self.hub or DEFAULT) if end else snap_position(point)
        arms = self.arms | (frozenset((start, end)) & TIPS.keys())
        result = replace(self, hub=hub, arms=frozenset(arms))
        if result == self:
            raise ValueError("Already connected")
        return result

    def connected(self, origin):
        if origin not in SOUTH and not (self.two_way and origin in REVERSE):
            return False
        return set(route_arms(origin)) <= self.arms

    def toggle(self, origin):
        if not self.connected(origin):
            raise ValueError("Connect this approach and the Bay Bridge first")
        return replace(self, closed=self.closed ^ {origin})

    @cached_property
    def routes(self):
        result = {}
        for key in SOUTH:
            if self.connected(key) and key not in self.closed:
                result[key] = (
                    Path(lane(key, self.hub)),
                    Path(connection(key, self.hub)),
                    Path(lane(BRIDGE, self.hub)),
                )
        if self.two_way:
            for key in REVERSE:
                if self.connected(key) and key not in self.closed:
                    result[key] = (
                        Path(opposing_lane(BRIDGE, self.hub)),
                        Path(connection(key, self.hub)),
                        Path(opposing_lane(route_arms(key)[1], self.hub)),
                    )
        return result

    def lengths(self):
        return {
            key: tuple(path.length for path in route)
            for key, route in self.routes.items()
        }

    def point(self, origin, s):
        entry, box, exit_road = self.routes[origin]
        if s <= entry.length:
            return entry.at(s)
        if s <= entry.length + box.length:
            return box.at(s - entry.length)
        return exit_road.at(s - entry.length - box.length)


def example(two_way=False):
    """Use the same two snapping commands as the editor."""
    plan = Plan(two_way=two_way).draw("us101", TIPS[BRIDGE])
    if two_way:
        plan = plan.draw(HUB, (616, 424))
    return plan.draw("i280", plan.hub)
