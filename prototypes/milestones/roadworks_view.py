"""Original schematic of committed roadworks traffic (no interpolated motion)."""

import tkinter as tk

WIDTH, HEIGHT = 850, 400
INK, PAPER, MUTED = "#153640", "#faf8ef", "#607b7f"
ROAD, WATER, LAND = "#29434c", "#dcebec", "#edf0df"
CYAN, RED = "#25e1e5", "#bd4238"
RECEIVING = frozenset(("transfer", "egress", "downstream"))


def receiving_vehicles(vehicles, direction):
    """Shared receiving occupancy includes every post-crossing stage."""
    return [
        v
        for v in vehicles
        if v.get("direction") == direction and v.get("stage") in RECEIVING
    ]


class RoadworksView:
    """850 × 400 logical child canvas; placement belongs to the caller."""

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

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(round(c * self.scale, 2) for c in coords), **options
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

    def _line(self, coords, color, width=1, **options):
        return self._shape(
            "line", coords, fill=color, width=max(0.5, width * self.scale), **options
        )

    def _vehicle(self, v, x, y, focus):
        selected = focus is not None and str(v.get("id")) == str(focus)
        w = 17 if v.get("kind") == "truck" else 11
        if selected:
            self._box(x - w / 2 - 3, y - 6, w + 6, 12, CYAN)
        self._box(
            x - w / 2, y - 3, w, 6, "#c7a8ed" if v.get("kind") == "truck" else "#f6c574"
        )
        if v.get("stopped"):
            self._box(x - 1, y - 3, 2, 6, RED)

    def draw(self, frame, focus=None):
        self.canvas.delete("all")
        vehicles = frame.get("vehicles", ())
        self._box(0, 0, WIDTH, HEIGHT, PAPER)
        self._box(240, 49, 370, 266, WATER)
        self._box(0, 49, 236, 266, LAND)
        self._box(614, 49, 236, 266, LAND)
        self._text(20, 23, "TWO CROSSINGS · ONE RECEIVING LIMIT", 15, anchor="w")
        self._text(
            830, 23, f"COMMITTED TICK {frame.get('tick', 0)}", 11, MUTED, anchor="e"
        )
        self._text(95, 66, "PENINSULA", 12)
        self._text(755, 66, "AWAY", 12)
        for route, y, title in (("gate", 135, "GATE"), ("bay", 264, "BAY")):
            self._text(425, y - 47, f"{title} · 2 LANES EACH WAY", 12)
            self._box(32, y - 29, 786, 58, ROAD)
            self._line((32, y, 818, y), "#efca79", 2)
            for sign in (-1, 1):
                self._line(
                    (32, y + sign * 15, 818, y + sign * 15), "#768c91", dash=(6, 7)
                )
            for direction, sign in (("in", -1), ("out", 1)):
                count = sum(
                    v.get("route") == route
                    and v.get("direction") == direction
                    and v.get("stage") == "waiting"
                    for v in vehicles
                )
                self._text(
                    130 if direction == "out" else 720,
                    y + sign * 39,
                    f"{count} waiting {'→' if sign == 1 else '←'}",
                    11,
                    MUTED,
                )
            for v in vehicles:
                if v.get("route") != route or v.get("stage") != "bridge":
                    continue
                progress = max(0.0, min(1.0, float(v.get("progress", 0))))
                outbound = v.get("direction") == "out"
                x = 252 + (progress if outbound else 1 - progress) * 346
                lane = 2 if v.get("lane") == 2 else 1
                yy = y + (1 if outbound else -1) * (7.5 if lane == 1 else 22)
                self._vehicle(v, x, yy, focus)
        if frame.get("closed", False):
            # The gate is at entry only; the remainder of the lane stays visible.
            self._line((244, 278, 244, 291), RED, 5)
            self._text(
                425,
                309,
                "BAY OUTBOUND · OUTER LANE ENTRY CLOSED",
                11,
                RED,
            )
        else:
            self._text(425, 309, "BAY OUT LANE 2 · ENTRY OPEN", 11, MUTED)
        capacity = max(0, int(frame.get("capacity", 5)))
        free = frame.get("free", {})
        for direction, x, label in (
            ("in", 20, "← PENINSULA RECEIVING"),
            ("out", 445, "AWAY RECEIVING →"),
        ):
            occupied = receiving_vehicles(vehicles, direction)
            spaces = max(0, int(free.get(direction, capacity - len(occupied))))
            color = RED if spaces == 0 else INK
            self._text(
                x, 333, f"{label}  {spaces}/{capacity} free", 11, color, anchor="w"
            )
            # Fixed panel width; collapse large capacities into an honest count.
            shown = min(capacity, 12)
            for i in range(shown):
                xx = x + i * 29
                self._box(xx, 345, 24, 14, "#f1cebd" if spaces == 0 else "#d9e1d7")
                if i < len(occupied):
                    self._vehicle(occupied[i], xx + 12, 352, focus)
            if capacity > shown:
                self._text(
                    x + shown * 29, 352, f"+{capacity - shown}", 10, MUTED, anchor="w"
                )
        self._text(
            425,
            373,
            "Each side shares spaces across both bridges, from handoff to final exit",
            10,
            MUTED,
        )
        self._text(
            20,
            391,
            "Gold car    Purple truck    Red stop marker    Cyan selection",
            10,
            MUTED,
            anchor="w",
        )
        approach = sum(v.get("stage") == "approach" for v in vehicles)
        self._text(830, 391, f"Before access   {approach}", 10, MUTED, anchor="e")
