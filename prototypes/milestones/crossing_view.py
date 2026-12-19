"""A schematic crossing view of committed regional traffic samples.

This is a transport diagram, not a geographic map. Vehicle positions are read
from bridge progress; upstream and downstream populations are shown as counts.
"""

import tkinter as tk
from collections import Counter

WIDTH, HEIGHT = 860, 405
INK = "#153640"
PAPER = "#faf8ef"
MUTED = "#607b7f"
WATER = "#dcebec"
LAND = "#edf0df"
ROAD = "#29434c"
CYAN = "#25e1e5"


def population_counts(vehicles):
    """Count each observed waiting or stopped-after-crossing vehicle once."""
    counts = Counter()
    for vehicle in vehicles:
        route, direction = vehicle.get("route"), vehicle.get("direction")
        if route not in ("bay", "gate") or direction not in ("out", "in"):
            continue
        if vehicle.get("stage") == "waiting":
            counts[route, direction, "queued"] += 1
        elif vehicle.get("stage") == "downstream" and vehicle.get("stopped"):
            counts[route, direction, "after"] += 1
    return counts


class CrossingView:
    """Child canvas with an 860 × 405 logical coordinate system."""

    def __init__(self, parent_canvas, scale):
        self.scale = scale
        self.canvas = tk.Canvas(
            parent_canvas,
            width=round(WIDTH * scale),
            height=round(HEIGHT * scale),
            background=PAPER,
            highlightthickness=0,
            borderwidth=0,
        )

    def _shape(self, method, coordinates, **options):
        return getattr(self.canvas, "create_" + method)(
            *(round(value * self.scale, 2) for value in coordinates), **options
        )

    def _text(self, x, y, text, size=12, color=INK, weight="normal", **options):
        return self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale)), weight),
            **options,
        )

    def _line(self, *coordinates, color=INK, width: float = 1, **options):
        return self._shape(
            "line",
            coordinates,
            fill=color,
            width=max(0.5, width * self.scale),
            **options,
        )

    def _box(self, x1, y1, x2, y2, color, **options):
        return self._shape(
            "rectangle", (x1, y1, x2, y2), fill=color, outline="", **options
        )

    def draw(self, case, frame, focus=None):
        self.canvas.delete("all")
        self._box(0, 0, WIDTH, HEIGHT, PAPER)
        self._box(244, 52, 636, 364, WATER)
        # Original abstract shore marks deliberately carry no place geometry.
        for points in (
            (0, 52, 234, 52, 226, 103, 242, 185, 229, 250, 241, 364, 0, 364),
            (860, 52, 646, 52, 637, 119, 652, 201, 638, 278, 650, 364, 860, 364),
        ):
            self._shape("polygon", points, fill=LAND, outline="")
        for y in (76, 207, 349):
            self._line(287, y, 340, y, color="#c5dedf")
            self._line(521, y + 5, 576, y + 5, color="#c5dedf")
        self._text(24, 25, "CROSSING THE BAY", 15, weight="bold", anchor="w")
        self._text(837, 25, "REGIONAL CONNECTIONS · SCHEMATIC", 10, MUTED, anchor="e")
        self._text(112, 72, "PENINSULA", 12, weight="bold")
        self._text(748, 72, "AWAY", 12, weight="bold")
        vehicles = frame.get("vehicles", ())
        counts = population_counts(vehicles)
        self._route("bay", 163, 3 if case == "wide" else 2, True, counts)
        self._route("gate", 302, 2, case == "gate", counts)
        for vehicle in vehicles:
            if vehicle.get("stage") != "bridge":
                continue
            route = vehicle.get("route")
            if route not in ("bay", "gate") or (route == "gate" and case != "gate"):
                continue
            self._vehicle(
                vehicle,
                163 if route == "bay" else 302,
                3 if route == "bay" and case == "wide" else 2,
                str(vehicle.get("id")) == str(focus) if focus is not None else False,
            )
        self._box(22, 381, 34, 387, "#f6c574")
        self._text(41, 384, "Car", 10, MUTED, anchor="w")
        self._box(85, 380, 103, 388, "#c7a8ed")
        self._text(110, 384, "Truck", 10, MUTED, anchor="w")
        self._box(168, 380, 182, 388, CYAN)
        self._text(189, 384, "Selected", 10, MUTED, anchor="w")
        unchosen = sum(
            v.get("route") is None and v.get("stage") == "approach" for v in vehicles
        )
        self._text(837, 384, f"Before route choice  {unchosen}", 11, MUTED, anchor="e")

    def _route(self, route, y, lanes, active, counts):
        title = "BAY BRIDGE" if route == "bay" else "GOLDEN GATE"
        self._text(440, y - 56, title, 14, INK if active else MUTED, "bold")
        self._text(
            440,
            y - 39,
            f"{lanes} lanes each way" if active else "UNBUILT · no connection",
            10,
            MUTED,
        )
        if not active:
            self._line(264, y, 616, y, color="#aabfc0", dash=(4, 6))
            return
        half = lanes * 9 + 3
        self._box(38, y - half + 4, 822, y + half + 5, "#cbd5cd")
        self._box(38, y - half, 822, y + half, ROAD)
        for edge in (-half, half):
            self._line(38, y + edge, 822, y + edge, color="#9bb4b5")
        self._line(38, y, 822, y, color="#efca79", width=1.5)
        for lane in range(1, lanes):
            for sign in (-1, 1):
                self._line(
                    39,
                    y + sign * (lane * 9 + 1),
                    821,
                    y + sign * (lane * 9 + 1),
                    color="#768c91",
                    dash=(7, 8),
                )
        # Piers stay outside traffic lanes and below all sampled vehicles.
        for x in (305, 575):
            for sign in (-1, 1):
                self._box(
                    x - 3,
                    y + sign * (half + 2) - 4,
                    x + 3,
                    y + sign * (half + 2) + 4,
                    "#af7864" if route == "gate" else "#8d9b99",
                )
        # Right-hand traffic. Vehicles leaving the peninsula travel east
        # below the median, with the inbound lanes above them.
        for direction, sign in (("out", 1), ("in", -1)):
            yy = y + sign * (half + 15)
            queued = counts[route, direction, "queued"]
            after = counts[route, direction, "after"]
            left = (
                f"Queued {queued} →"
                if direction == "out"
                else f"← Stopped after {after}"
            )
            right = (
                f"Stopped after {after} →"
                if direction == "out"
                else f"← Queued {queued}"
            )
            self._text(132, yy, left, 11, MUTED)
            self._text(738, yy, right, 11, MUTED)
            self._line(
                396 if direction == "out" else 472,
                y + sign * (half - 4),
                472 if direction == "out" else 396,
                y + sign * (half - 4),
                color="#9db4b7",
                arrow="last",
                arrowshape=(5, 6, 2),
            )

    def _vehicle(self, vehicle, y, lanes, selected):
        direction = vehicle.get("direction")
        if direction not in ("out", "in"):
            return
        lane = min(lanes, max(1, int(vehicle.get("lane", 1))))
        progress = min(1.0, max(0.0, float(vehicle.get("progress", 0))))
        x = 250 + 380 * (progress if direction == "out" else 1 - progress)
        yy = y + (1 if direction == "out" else -1) * (lane * 9 - 3.5)
        truck = vehicle.get("kind") == "truck"
        length = 16 if truck else 10
        color = CYAN if selected else "#c7a8ed" if truck else "#f6c574"
        if selected:
            self._shape(
                "rectangle",
                (x - length / 2 - 3, yy - 5, x + length / 2 + 3, yy + 5),
                fill="",
                outline=CYAN,
                width=max(1, self.scale),
            )
        self._box(x - length / 2 + 1, yy - 1, x + length / 2 + 1, yy + 4, "#142e37")
        self._box(x - length / 2, yy - 3, x + length / 2, yy + 3, color)
        nose = x + (length / 2 - 2) * (1 if direction == "out" else -1)
        self._line(nose, yy - 2, nose, yy + 2, color="#365c67")
