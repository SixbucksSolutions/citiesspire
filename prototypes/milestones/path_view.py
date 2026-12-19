"""Original, direction-aware schematic for the turn-sequence experiment."""

import math
import tkinter as tk
from itertools import pairwise

WIDTH, HEIGHT = 852, 442
PAPER, INK, MUTED = "#faf8ef", "#153640", "#617b7e"
ROAD, LAND = "#29434c", "#e9eddf"
TEAL, GOLD, CYAN, RED = "#219b92", "#e2b34d", "#25e1e5", "#d34940"
type Point = tuple[float, float]
type Path = tuple[str, ...]

GEOMETRY: dict[str, tuple[Point, ...]] = {
    "s_in": ((515, 405), (515, 251)),
    "n_out": ((515, 191), (515, 37)),
    "n_in": ((337, 37), (337, 191)),
    "s_out": ((337, 251), (337, 405)),
    "e_in": ((811, 210), (545, 210)),
    "w_out": ((307, 210), (41, 210)),
    "w_in": ((41, 232), (307, 232)),
    "e_out": ((545, 232), (811, 232)),
    "ba": ((485, 210), (367, 210)),
    "ab": ((367, 232), (485, 232)),
    "west_loop": (
        (307, 193),
        (275, 160),
        (230, 160),
        (195, 180),
        (195, 262),
        (230, 282),
        (275, 282),
        (307, 249),
    ),
    "east_loop": (
        (545, 249),
        (577, 282),
        (622, 282),
        (657, 262),
        (657, 180),
        (622, 160),
        (577, 160),
        (545, 193),
    ),
}
GATES = {"n_in": (337, 48), "n_out": (515, 48), "s_out": (337, 394), "s_in": (515, 394)}


def point_on(points: tuple[Point, ...], progress: float) -> Point:
    """Interpolate by distance, including around bypass corners."""
    lengths = [math.dist(a, b) for a, b in pairwise(points)]
    remaining = max(0.0, min(1.0, progress)) * sum(lengths)
    for a, b, length in zip(points[:-1], points[1:], lengths, strict=True):
        if remaining <= length:
            t = remaining / length if length else 0
            return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        remaining -= length
    return points[-1]


def connector(first: str, second: str) -> tuple[Point, ...]:
    """Quadratic connector follows the intersection associated with its ends."""
    start, end = GEOMETRY[first][-1], GEOMETRY[second][0]
    center = (337, 221) if start[0] < 426 else (515, 221)
    return tuple(
        (
            (1 - t) ** 2 * start[0] + 2 * (1 - t) * t * center[0] + t * t * end[0],
            (1 - t) ** 2 * start[1] + 2 * (1 - t) * t * center[1] + t * t * end[1],
        )
        for t in (i / 16 for i in range(17))
    )


def route_geometry(path: Path) -> tuple[Point, ...]:
    """Continuous directed polyline, usable without a Tk display."""
    points: list[Point] = []
    for index, key in enumerate(path):
        if index:
            points.extend(connector(path[index - 1], key))
        points.extend(GEOMETRY[key])
    return tuple(points)


def gate_at(x: float, y: float) -> str | None:
    """Hit targets are in logical coordinates, independent of rendering scale."""
    return next(
        (
            key
            for key, (gx, gy) in GATES.items()
            if abs(gx - x) <= 42 and abs(gy - y) <= 17
        ),
        None,
    )


class PathView:
    """Child canvas; caller owns placement and playback."""

    def __init__(self, parent_canvas, scale: float, on_select):
        self.scale = scale
        self.on_select = on_select
        self.canvas = tk.Canvas(
            parent_canvas,
            width=round(WIDTH * scale),
            height=round(HEIGHT * scale),
            background=PAPER,
            highlightthickness=0,
            borderwidth=0,
        )
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Motion>", self._hover)

    def _click(self, event):
        key = gate_at(event.x / self.scale, event.y / self.scale)
        if key:
            self.on_select(key)

    def _hover(self, event):
        self.canvas.configure(
            cursor="hand2"
            if gate_at(event.x / self.scale, event.y / self.scale)
            else ""
        )

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(v * self.scale for v in coords), **options
        )

    def _line(self, points, color, width: float = 1, **options):
        return self._shape(
            "line",
            [v for p in points for v in p],
            fill=color,
            width=width * self.scale,
            **options,
        )

    def _box(self, x, y, w, h, color, **options):
        return self._shape(
            "rectangle", (x, y, x + w, y + h), fill=color, outline="", **options
        )

    def _text(self, x, y, text, size=11, color=INK, **options):
        return self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale))),
            **options,
        )

    def _route(self, path, color, width=3, **options):
        if not path:
            return
        points = route_geometry(path)
        self._line(points, color, width, **options)
        for key in path:
            pts = GEOMETRY[key]
            self._line(
                (point_on(pts, 0.46), point_on(pts, 0.60)),
                color,
                width,
                arrow="last",
                arrowshape=tuple(v * self.scale for v in (7, 8, 3)),
            )

    def draw(
        self,
        frame: dict,
        selected: Path,
        alternate: Path,
        entry: str | None,
        exit: str | None,
        applied: bool,
        slot: int,
        *,
        closed_loop: str | None = None,
    ):
        self.canvas.delete("all")
        self._box(14, 14, 824, 414, LAND)
        self._box(381, 14, 90, 414, "#dce9df")
        for y in (92, 340):
            for x in (90, 140, 712, 762):
                self._shape(
                    "oval", (x - 7, y - 7, x + 7, y + 7), fill="#cddbc6", outline=""
                )
        self._text(426, 87, "DIVIDED\nAVENUE", 11, MUTED, justify="center")
        self._text(96, 115, "WEST BYPASS", 11, MUTED)
        self._text(755, 326, "EAST BYPASS", 11, MUTED)
        # Continuous road bed and junctions, then lane markings.
        for key, pts in GEOMETRY.items():
            self._line(pts, PAPER, 26 if "loop" in key else 27)
            self._line(pts, ROAD, 20)
        for x in (337, 515):
            self._box(x - 30, 191, 60, 60, ROAD)
        self._line(((41, 221), (811, 221)), "#a9b9ad", 1, dash=(5, 6))
        for x in (195, 657):
            # Bypass deck spans the cross street: no intersection or shared lane.
            self._line(((x, 195), (x, 247)), PAPER, 30)
            self._line(((x, 195), (x, 247)), ROAD, 20)
            for dx in (-13, 13):
                self._line(((x + dx, 196), (x + dx, 246)), MUTED, 2)
        self._text(122, 308, "BRIDGE • no junction", 10, MUTED)
        self._text(731, 135, "BRIDGE • no junction", 10, MUTED)
        for pts in GEOMETRY.values():
            self._line(
                (point_on(pts, 0.46), point_on(pts, 0.55)), "#9ab0b2", 1.5, arrow="last"
            )
        self._route(alternate, GOLD, 5)
        self._route(selected, TEAL, 3, dash=(5, 4) if applied else ())
        # The ordered restriction leaves both individual left turns open.
        if applied and len(selected) >= 3:
            order = "B → A" if selected[0] == "s_in" else "A → B"
            self._box(359, 273, 134, 48, PAPER)
            self._text(426, 286, order + "   /   NO U-TURN", 10, RED)
            self._text(426, 306, "ordered sequence only", 10, MUTED)
        if closed_loop in ("west_loop", "east_loop"):
            points = GEOMETRY[closed_loop]
            self._line(points, MUTED, 6, dash=(3, 4))
            for progress in (0.12, 0.88):
                x, y = point_on(points, progress)
                self._line(((x - 7, y - 7), (x + 7, y + 7)), PAPER, 6)
                self._line(((x - 7, y - 7), (x + 7, y + 7)), RED, 3)
            x, y = (104, 139) if closed_loop == "west_loop" else (749, 350)
            self._box(x - 57, y - 11, 114, 22, PAPER)
            self._text(x, y, "BYPASS CLOSED", 10, RED)
        for name, x in (("A", 337), ("B", 515)):
            phase = frame.get("green", {}).get(name, "vertical")
            label_x, label_y = (294, 270) if name == "A" else (558, 172)
            self._box(label_x - 10, label_y - 10, 20, 20, PAPER)
            self._text(label_x, label_y, name, 12)
            for direction, sx, sy in (
                ("vertical", x + 20, 179),
                ("horizontal", x - 42, 233),
            ):
                self._box(sx - 6, sy - 6, 12, 12, INK)
                self._shape(
                    "oval",
                    (sx - 3, sy - 3, sx + 3, sy + 3),
                    fill=TEAL if phase == direction else RED,
                    outline="",
                )
        for key, (x, y) in GATES.items():
            active = key in (entry, exit)
            self._box(x - 42, y - 17, 84, 34, TEAL if active else PAPER)
            label = (
                ("↓" if key in ("n_in", "s_out") else "↑")
                + " "
                + ("ENTER" if key.endswith("in") else "EXIT")
            )
            self._text(x, y, label, 12, PAPER if active else INK)
        for vehicle in frame.get("vehicles", []):
            key = vehicle["link"]
            if key not in GEOMETRY:
                continue
            points = (
                connector(key, vehicle["next"])
                if vehicle.get("crossing") and vehicle.get("next") in GEOMETRY
                else GEOMETRY[key]
            )
            x, y = point_on(points, vehicle["progress"])
            a = point_on(points, max(0, vehicle["progress"] - 0.01))
            b = point_on(points, min(1, vehicle["progress"] + 0.01))
            angle = math.atan2(b[1] - a[1], b[0] - a[0])
            tracked = vehicle.get("slot") == slot
            if tracked:
                self._shape(
                    "oval",
                    (x - 11, y - 11, x + 11, y + 11),
                    outline=CYAN,
                    width=2 * self.scale,
                )
            length = 13 if vehicle.get("kind") == "truck" else 9
            corners = tuple(
                (
                    x + u * math.cos(angle) - v * math.sin(angle),
                    y + u * math.sin(angle) + v * math.cos(angle),
                )
                for u, v in (
                    (-length / 2, -3),
                    (length / 2, -3),
                    (length / 2, 3),
                    (-length / 2, 3),
                )
            )
            self._shape(
                "polygon",
                [v for p in corners for v in p],
                fill=RED if vehicle.get("stopped") else CYAN if tracked else PAPER,
                outline=INK,
                width=0.7 * self.scale,
            )
        self._text(337, 20, "NORTH • southbound ↓", 10, MUTED)
        self._text(515, 20, "NORTH • northbound ↑", 10, MUTED)
        self._text(337, 423, "SOUTH • exit", 10, MUTED)
        self._text(515, 423, "SOUTH • entry", 10, MUTED)
        self._text(426, 369, "1 lane / direction", 10, MUTED)
