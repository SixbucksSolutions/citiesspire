"""Original fixed-site transport schematic; only committed deck positions move."""

import tkinter as tk

WIDTH, HEIGHT = 850, 368
INK, MUTED = "#183b43", "#58747a"
PAPER, LAND, WATER = "#faf9f2", "#edf0df", "#dcecee"
ROAD, FOCUS, MOVED = "#314e58", "#f4bd55", "#a64427"
COLORS = {"commute": "#9de2cf", "shop": "#e5b9e8", "freight": "#fac58a"}


def site_position(site):
    """Stable diagram positions depend on fixed site identity and recorded zone."""
    if site["side"] == "away":
        return 758, 184
    north = site["zone"] == "north"
    return {
        "homes": (100, 280),
        "shops": (100, 91),
        "jobs": (242, 85 if north else 293),
        "freight": (242, 143 if north else 207),
    }[site["key"]]


class DemandView:
    """Child canvas, 850 × 368 logical pixels, with no simulation state."""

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
            *(v * self.scale for v in coords), **options
        )

    def _text(self, x, y, text, size=12, color=INK, **options):
        self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale)), "bold"),
            **options,
        )

    def _line(self, coords, color=ROAD, width=3, **options):
        self._shape("line", coords, fill=color, width=width * self.scale, **options)

    def _box(self, coords, color, **options):
        self._shape("rectangle", coords, fill=color, outline="", **options)

    def draw(self, sites, frame, trip, route):
        self.canvas.delete("all")
        self._box((0, 0, WIDTH, HEIGHT), PAPER)
        self._box((0, 42, 359, 341), LAND)
        self._box((359, 42, 685, 341), WATER)
        self._box((685, 42, 850, 341), LAND)
        self._text(20, 21, "PENINSULA  /  REGIONAL TRIPS", 14, anchor="w")
        self._text(830, 21, "SCHEMATIC", 11, MUTED, anchor="e")
        self._text(18, 184, "PENINSULA", 11, MUTED, angle=90)
        for y in (166, 204):
            self._line((422, y, 473, y), "#bfdce0", 1)
            self._line((571, y + 5, 622, y + 5), "#bfdce0", 1)
        # Fixed local access and regional links show topology, never occupancy.
        self._line((326, 85, 326, 293), "#829795", 5)
        self._line((710, 88, 710, 280), "#829795", 5)
        self._line((710, 184, 758, 184), "#829795", 5)
        for site in sites:
            x, y = site_position(site)
            if site["side"] != "away":
                self._line((x, y, 326, y), "#829795", 3)
        for name, y in (("gate", 88), ("bay", 280)):
            self._box((326, y - 29, 710, y + 29), ROAD)
            self._line((326, y, 710, y), "#e7cc88", 2)
            for offset in (-14, 14):
                self._line(
                    (328, y + offset, 708, y + offset), "#82989e", 1, dash=(5, 5)
                )
            self._text(
                520, y - 42, "GOLDEN GATE" if name == "gate" else "BAY BRIDGE", 13
            )
            self._text(652, y - 42, "← IN   /   OUT →", 10, MUTED)
        if trip and route in ("gate", "bay"):
            by_id = {s["id"]: s for s in sites}
            y = 88 if route == "gate" else 280
            lane_y = y + (1 if trip["direction"] == "out" else -1) * (
                7 + 14 * (trip.get("lane", 1) - 1)
            )
            for field in ("from_id", "to_id"):
                site = by_id.get(trip.get(field))
                if site:
                    x, sy = site_position(site)
                    spine = 710 if site["side"] == "away" else 326
                    self._line((x, sy, spine, sy, spine, lane_y), FOCUS, 4)
            self._line((326, lane_y, 710, lane_y), FOCUS, 3)
        for v in frame.get("vehicles", ()):
            self._vehicle(v, trip)
        for site in sites:
            self._site(site, trip)
        self._text(
            20, 355, "Vehicle positions shown on bridges only", 11, MUTED, anchor="w"
        )
        self._text(
            830,
            355,
            "Amber = selected route · Rust = moved site",
            11,
            MUTED,
            anchor="e",
        )

    def _site(self, site, trip):
        x, y = site_position(site)
        moved = site.get("moved", False)
        role = ""
        if trip:
            if site["id"] == trip.get("from_id"):
                role = "ORIGIN"
            elif site["id"] == trip.get("to_id"):
                role = "DESTINATION"
        edge = MOVED if moved else FOCUS if role else "#688581"
        self._shape(
            "oval",
            (x - 22, y - 22, x + 22, y + 22),
            fill=PAPER,
            outline=edge,
            width=(3 if moved or role else 1.5) * self.scale,
        )
        key = site["key"]
        if key == "homes":
            self._shape(
                "polygon",
                (x - 13, y - 2, x, y - 14, x + 13, y - 2),
                fill=INK,
                outline="",
            )
            self._box((x - 10, y - 2, x + 10, y + 12), INK)
            self._box((x - 3, y + 3, x + 3, y + 12), PAPER)
        elif key == "shops":
            self._box((x - 12, y - 6, x + 12, y + 12), INK)
            self._box((x - 15, y - 11, x + 15, y - 4), "#48998d")
            self._box((x - 4, y + 2, x + 3, y + 12), PAPER)
        elif key == "jobs":
            self._box((x - 10, y - 15, x + 10, y + 14), INK)
            for dx in (-5, 4):
                for dy in (-9, -1, 7):
                    self._box((x + dx, y + dy, x + dx + 3, y + dy + 3), PAPER)
        elif key == "freight":
            self._box((x - 15, y - 9, x + 7, y + 8), INK)
            self._box((x + 8, y - 3, x + 15, y + 8), INK)
            for dx in (-9, 10):
                self._shape(
                    "oval",
                    (x + dx - 3, y + 6, x + dx + 3, y + 12),
                    fill=INK,
                    outline=PAPER,
                )
        else:
            self._text(x, y, "↔", 25)
        name = {
            "homes": "Homes",
            "shops": "Shops",
            "jobs": "Jobs",
            "freight": "Freight",
            "away": "Away",
        }[key]
        self._text(x, y + 31, name, 13)
        if moved:
            self._text(x, y - 32, "MOVED ↑", 10, MOVED)
        if role:
            # Side labels avoid obscuring the fixed-site name and relocation badge.
            if moved:
                self._text(x - 29, y - 13, role, 9, "#785209", anchor="e")
            else:
                self._text(x, y - 32, role, 9, "#785209")

    def _vehicle(self, v, trip):
        if v.get("stage") != "bridge" or v.get("route") not in ("gate", "bay"):
            return
        if v.get("direction") not in ("in", "out") or v.get("lane") not in (1, 2):
            return
        progress = max(0, min(1, v["progress"]))
        out = v["direction"] == "out"
        x = 359 + 326 * (progress if out else 1 - progress)
        y = (88 if v["route"] == "gate" else 280) + (1 if out else -1) * (
            7 + 14 * (v["lane"] - 1)
        )
        half = 8 if v.get("kind") == "truck" else 5
        focused = trip and v["id"] == trip["id"]
        if focused:
            self._box((x - half - 3, y - 6, x + half + 3, y + 6), FOCUS)
        self._box(
            (x - half, y - 3, x + half, y + 3), COLORS.get(v.get("purpose"), "#d8e5ee")
        )
