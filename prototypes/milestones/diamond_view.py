"""Original directed schematic of an elevated diamond and its surface terminals.

Coordinates are presentation data only; the network decides every legal turn.
"""

import math
from itertools import pairwise

from diamond_network import STOCK

PAPER, INK, MUTED = "#fcfbf6", "#153942", "#506970"
ROAD, LAND, TEAL = "#29434c", "#e9eddf", "#007a70"
GOLD, CYAN, RED = "#e2b34d", "#25e1e5", "#b84022"
type Point = tuple[float, float]

GEOMETRY: dict[str, tuple[Point, ...]] = {
    "eb_inner": ((48, 346), (222, 346)),
    "eb_outer": ((48, 370), (148, 370), (190, 380), (222, 394)),
    "eb_main": ((238, 346), (612, 346)),
    "eb_out": ((636, 346), (802, 346)),
    "wb_inner": ((802, 322), (636, 322)),
    "wb_outer": ((802, 298), (702, 298), (668, 288), (636, 274)),
    "wb_main": ((612, 322), (238, 322)),
    "wb_out": ((222, 322), (48, 322)),
    "eb_off": ((238, 394), (278, 410), (346, 434), (398, 454)),
    "eb_on": ((452, 454), (508, 432), (568, 386), (612, 370)),
    "wb_off": ((612, 274), (568, 254), (508, 234), (452, 214)),
    "wb_on": ((398, 214), (346, 236), (278, 278), (238, 298)),
    "n_in": ((414, 158), (414, 198)),
    "n_out": ((438, 198), (438, 158)),
    "s_in": ((438, 544), (438, 470)),
    "s_out": ((414, 470), (414, 544)),
    "ab": ((414, 230), (414, 438)),
    "ba": ((438, 438), (438, 230)),
    "next_exit": (
        (684, 382),
        (746, 408),
        (792, 422),
        (818, 390),
        (818, 196),
        (790, 172),
        (486, 172),
        (438, 158),
    ),
}
DECK = frozenset(
    key
    for key in GEOMETRY
    if key.startswith(("eb_", "wb_"))
    and key not in {"eb_off", "eb_on", "wb_off", "wb_on"}
)
SURFACE = frozenset({"n_in", "n_out", "s_in", "s_out", "ab", "ba"})


def point_on(points: tuple[Point, ...], progress: float) -> Point:
    """Distance-based interpolation, independent of Tk and frame frequency."""
    lengths = [math.dist(a, b) for a, b in pairwise(points)]
    remaining = min(1.0, max(0.0, progress)) * sum(lengths)
    for a, b, length in zip(points[:-1], points[1:], lengths, strict=True):
        if remaining <= length:
            ratio = remaining / length if length else 0
            return a[0] + ratio * (b[0] - a[0]), a[1] + ratio * (b[1] - a[1])
        remaining -= length
    return points[-1]


def connector(first: str, second: str) -> tuple[Point, ...]:
    """Join the exact directed lane ends through their shared terminal."""
    start, end = GEOMETRY[first][-1], GEOMETRY[second][0]
    if (first, second) == ("eb_main", "next_exit"):
        # The downstream exit diverges after the on-ramp joins. Routing its
        # diagonal across the on-ramp would invent an extra crossing.
        return start, (636, 346), (656, 346), end
    if first in SURFACE or second in SURFACE:
        center = (426, 214 if min(start[1], end[1]) < 250 else 454)
        return tuple(
            (
                (1 - t) ** 2 * start[0] + 2 * t * (1 - t) * center[0] + t * t * end[0],
                (1 - t) ** 2 * start[1] + 2 * t * (1 - t) * center[1] + t * t * end[1],
            )
            for t in (i / 16 for i in range(17))
        )
    return start, end


def vehicle_point(vehicle: dict) -> Point:
    """Crossing frames interpolate between links, never across their interiors."""
    points = GEOMETRY[vehicle["link"]]
    if vehicle.get("crossing") and vehicle.get("next") in GEOMETRY:
        points = connector(vehicle["link"], vehicle["next"])
    return point_on(points, vehicle["progress"])


class DiamondView:
    """Draw into the parent's canvas; the parent owns clearing and all controls."""

    def __init__(self, canvas, scale: float):
        self.canvas, self.scale = canvas, scale

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(value * self.scale for value in coords), tags="road_map", **options
        )

    def _line(self, points, color, width: float = 1, **options):
        return self._shape(
            "line",
            [v for p in points for v in p],
            fill=color,
            width=width * self.scale,
            **options,
        )

    def _text(self, x, y, text, size=10, color=MUTED, **options):
        return self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale))),
            **options,
        )

    def _road(self, key):
        points = GEOMETRY[key]
        if key == "next_exit":
            self._line(points, "#b3c4b4", 13, dash=(8, 5))
            self._line(points, MUTED, 2, dash=(8, 5))
        else:
            self._line(points, PAPER, 22)
            self._line(points, ROAD, 18)
        self._line(
            (point_on(points, 0.50), point_on(points, 0.61)),
            "#a9c1bd",
            1.5,
            arrow="last",
            arrowshape=tuple(v * self.scale for v in (6, 7, 3)),
        )

    def _connections(self, available, *, surface):
        """Paint only legal transitions, using the same paths as moving bodies."""
        for first, targets in STOCK.network().moves.items():
            for second in targets:
                if first not in available or second not in available:
                    continue
                if (first in SURFACE or second in SURFACE) != surface:
                    continue
                points = connector(first, second)
                self._line(points, PAPER, 22)
                self._line(points, ROAD, 18)

    def _route(self, route, keys):
        for index, key in enumerate(route):
            if key not in keys:
                continue
            points = GEOMETRY[key]
            self._line(points, GOLD, 4)
            if index and route[index - 1] in GEOMETRY:
                self._line(connector(route[index - 1], key), GOLD, 4)
            self._line(
                (point_on(points, 0.65), point_on(points, 0.76)),
                GOLD,
                3,
                arrow="last",
                arrowshape=tuple(v * self.scale for v in (8, 9, 4)),
            )

    def _vehicles(self, frame, slot, keys):
        if frame is None:
            return
        for car in frame["vehicles"]:
            if car["link"] not in keys:
                continue
            x, y = vehicle_point(car)
            selected = car["slot"] == slot
            color = RED if car.get("stopped") else "#84e4c0"
            self._shape(
                "oval",
                (x - 4, y - 4, x + 4, y + 4),
                fill=color,
                outline=CYAN if selected else INK,
                width=(3 if selected else 1) * self.scale,
            )

    def draw(self, design, frame, route, slot, *, preview=False):
        """Grade order is surface, ramps, then deck: the crossing is not a node."""
        self._shape("rectangle", (18, 136, 838, 566), fill=LAND, outline="")
        for x, y in ((100, 220), (150, 244), (690, 480), (738, 502)):
            self._shape(
                "oval", (x - 13, y - 13, x + 13, y + 13), fill="#ccdcc5", outline=""
            )
        missing = design.missing
        available = set(GEOMETRY) - ({missing} if missing else set())
        lower = available - DECK
        for key in GEOMETRY:
            if key in lower:
                self._road(key)
        for y in (214, 454):
            self._shape("rectangle", (398, y - 16, 452, y + 16), fill=ROAD, outline="")
        self._connections(available, surface=True)
        self._route(route, lower)
        self._vehicles(None if preview else frame, slot, SURFACE)
        # A shadow and edge rails establish an elevated deck above the avenue.
        self._line(((366, 337), (486, 337)), "#b9c6b4", 88)
        self._line(((366, 334), (486, 334)), PAPER, 84)
        # Continuous through lanes include the short split/merge connectors.
        for y in (322, 346):
            self._line(((48, y), (802, y)), PAPER, 22)
            self._line(((48, y), (802, y)), ROAD, 18)
        for key in GEOMETRY:
            if key in DECK:
                self._road(key)
        self._connections(available, surface=False)
        for y in (292, 376):
            self._line(((366, y), (486, y)), MUTED, 2)
        self._line(((48, 334), (802, 334)), "#b8c9c0", 1, dash=(5, 5))
        self._route(route, DECK)
        # Ramp vehicles stay above the connector paint as they join the deck.
        self._vehicles(None if preview else frame, slot, available - SURFACE)
        if not missing:
            self._text(225, 440, "EB OFF", 10)
        if missing:
            self._line(GEOMETRY[missing], RED, 3, dash=(5, 5))
            x, y = point_on(GEOMETRY[missing], 0.5)
            self._shape(
                "oval",
                (x - 11, y - 11, x + 11, y + 11),
                fill=PAPER,
                outline=RED,
                width=2 * self.scale,
            )
            self._line(((x - 5, y - 5), (x + 5, y + 5)), RED, 2)
            self._line(((x - 5, y + 5), (x + 5, y - 5)), RED, 2)
            self._text(224, 463, "EB EXIT REMOVED", 10, RED)
        for terminal, y in (("A", 214), ("B", 454)):
            self._text(470, y - 18 if terminal == "A" else y + 18, terminal, 12, INK)
            phase = (
                frame["green"][terminal] if frame is not None and not preview else None
            )
            for x, flow in ((387, "ramp"), (465, "surface")):
                color = TEAL if phase == flow else RED if phase else MUTED
                self._shape(
                    "oval", (x - 4, y - 4, x + 4, y + 4), fill=color, outline=PAPER
                )
        for x, y, text in (
            (28, 334, "W"),
            (799, 369, "E"),
            (426, 144, "N"),
            (426, 558, "S"),
        ):
            self._text(x, y, text, 13, INK)
        self._text(665, 155, "NEXT EXIT • OFF SITE", 10)
        self._text(515, 274, "ELEVATED FREEWAY", 10)
        self._text(274, 524, "SURFACE STREET  /  SIGNALS A + B", 10)
        self._text(184, 268, "WB ON", 9)
        self._text(664, 260, "WB OFF", 9)
        self._text(663, 433, "EB ON", 9)
        self._text(128, 395, "INNER = THROUGH", 9)
        self._text(128, 412, "OUTER = EXIT", 9)
