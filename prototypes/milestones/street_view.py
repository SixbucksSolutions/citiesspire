"""Original parcel schematic. All footprints derive from the portable street data.

The block is expanded horizontally for legibility; this is not a survey drawing.
Dashed peripheral paths represent the separate off-block bypass, not its alignment.
"""

import tkinter as tk

import street_catalog as catalog

WIDTH, HEIGHT = 852, 444
PAPER, INK, MUTED = "#f6f3e9", "#173c45", "#577077"
ROAD, LOT, BUILDING = "#304751", "#e1e7d5", "#c1cfbd"
GOLD, RED, CYAN = "#dfa44c", "#b9433d", "#24e1e5"
type Point = tuple[float, float]


def project(x: float, y: float) -> Point:
    """Physical metres to logical pixels; east right, south down."""
    return 126 + 6 * x, 222 + 4.2 * y


def bounds(rect: tuple[float, float, float, float]) -> tuple[float, ...]:
    return (*project(rect[0], rect[1]), *project(rect[2], rect[3]))


def parcel_at(x: float, y: float) -> str | None:
    """Hit-test actual lot geometry, in logical canvas coordinates."""
    for parcel in catalog.PARCELS:
        x1, y1, x2, y2 = bounds(parcel.lot)
        if x1 <= x <= x2 and y1 <= y <= y2:
            return parcel.id
    return None


def lane_centers(street: catalog.Street) -> dict[str, float]:
    """Accumulate the exact ordered physical section, including non-travel parts."""
    edge = -street.width / 2
    result = {}
    for part in street.parts:
        if part.kind == "travel":
            result[part.key] = edge + part.width / 2
        edge += part.width
    return result


def vehicle_point(street: catalog.Street, link: str, progress: float) -> Point | None:
    """Only draw vehicles actually on this block or its declared bypass."""
    t = min(1.0, max(0.0, progress))
    if link in ("ab_bypass", "ba_bypass"):
        return (
            126 + 600 * (t if link == "ab_bypass" else 1 - t),
            416 if link == "ab_bypass" else 42,
        )
    for part in street.lanes:
        if part.key == link:
            return project(
                100 * (t if part.direction == "east" else 1 - t),
                lane_centers(street)[link],
            )
    return None


class StreetView:
    """A passive map; parent owns simulation, selection details and placement."""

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
        selected = parcel_at(event.x / self.scale, event.y / self.scale)
        if selected:
            self.on_select(selected)

    def _hover(self, event):
        self.canvas.configure(
            cursor="hand2"
            if parcel_at(event.x / self.scale, event.y / self.scale)
            else ""
        )

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(v * self.scale for v in coords), **options
        )

    def _text(self, x, y, text, *, color=INK, size=9, **options):
        return self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(8, round(size * self.scale))),
            **options,
        )

    def _rect(self, rect, fill, **options):
        return self._shape("rectangle", bounds(rect), fill=fill, **options)

    def draw(
        self,
        street: catalog.Street,
        frame: dict,
        *,
        preview: bool,
        slot: int,
        bypass: bool,
        selected: str | None = None,
    ):
        self.canvas.delete("all")
        impact = catalog.impact(street)
        removed = {p.id for p in impact.removed}
        affected = {p.id for p in impact.affected}
        self._text(22, 17, "A—B  /  STREET & FRONTAGES", anchor="w", size=11)
        self._text(
            830,
            17,
            "PREVIEW" if preview else "COMMITTED",
            anchor="e",
            color=RED if preview else MUTED,
            size=10,
        )
        for parcel in catalog.PARCELS:
            lost, touched = parcel.id in removed, parcel.id in affected
            self._rect(parcel.lot, LOT, outline="#a2b59f", width=self.scale)
            x1, y1, x2, y2 = parcel.lot
            # Restrained symbols are decorative, not measured landscape inventory.
            tx, ty = project((x1 + x2) / 2, y1 + 3 if y1 > 0 else y2 - 3)
            self._shape(
                "oval", (tx - 3, ty - 3, tx + 3, ty + 3), fill="#a6bc93", outline=""
            )
            if lost and not preview:
                # Center the label in the remaining frontage, clear of the new curb.
                outer = y1 if y1 < 0 else y2
                curb = (-1 if y1 < 0 else 1) * street.width / 2
                self._text(
                    *project((x1 + x2) / 2, (outer + curb) / 2),
                    "VACANT",
                    color=MUTED,
                    size=8,
                )
            else:
                self._rect(
                    parcel.building,
                    "#f1d0bd" if lost else BUILDING,
                    outline=RED if lost else "#7e9789",
                    width=self.scale,
                )
                x1, y1, x2, y2 = parcel.building
                self._text(
                    *project((x1 + x2) / 2, (y1 + y2) / 2),
                    "" if lost else parcel.use,
                    color=RED if lost else INK,
                    size=8,
                )
                px1, py1, px2, _py2 = bounds(parcel.building)
                for wx in (px1 + 6, px2 - 6):
                    self._shape(
                        "line",
                        (wx, py1 + 3, wx, py1 + 7),
                        fill="#eef0e4",
                        width=2 * self.scale,
                    )
            if touched:
                x1, y1, x2, y2 = parcel.lot
                lo, hi = max(y1, -street.width / 2), min(y2, street.width / 2)
                if lo < hi:
                    self._rect((x1, lo, x2, hi), GOLD, outline="", stipple="gray50")
        # Physical corridor overlays frontage; buildings beyond it remain visible.
        edge = -street.width / 2
        colors = {
            "travel": ROAD,
            "sidewalk": "#ddd7c8",
            "bike": "#77aa9b",
            "median": "#afbd85",
            "shoulder": "#89989a",
        }
        for part in street.parts:
            self._rect(
                (0, edge, 100, edge + part.width),
                colors[part.kind],
                outline=PAPER,
                width=0.6 * self.scale,
            )
            if part.kind == "travel":
                for x in (12, 88):
                    px, py = project(x, edge + part.width / 2)
                    d = 1 if part.direction == "east" else -1
                    self._shape(
                        "line",
                        (px - 11 * d, py, px + 11 * d, py),
                        fill="#bac9cb",
                        arrow="last",
                        width=self.scale,
                    )
            edge += part.width
        # Overlay land acquisition so it remains visible above the new pavement.
        for parcel in catalog.PARCELS:
            if parcel.id in affected:
                self._rect(parcel.lot, "", outline=GOLD, width=2 * self.scale)
                x1, y1, x2, y2 = parcel.lot
                lo, hi = max(y1, -street.width / 2), min(y2, street.width / 2)
                if lo < hi:
                    self._rect((x1, lo, x2, hi), GOLD, outline="", stipple="gray50")
            if preview and parcel.id in removed:
                self._rect(parcel.building, "", outline=RED, width=2 * self.scale)
                x1, y1, x2, y2 = parcel.building
                # Label on the outward edge, clear of the proposed pavement.
                py = y1 - 1.8 if y1 < 0 else y2 + 1.8
                self._text(
                    *project((x1 + x2) / 2, py), parcel.use + " ×", color=RED, size=9
                )
            if parcel.id == selected:
                self._rect(parcel.lot, "", outline="#087f83", width=3 * self.scale)
        for y in (-5, 5):
            px, py = project(0, y)
            self._shape(
                "line",
                (px, py, px + 600, py),
                fill="#afc5cc",
                dash=(2, 5),
                width=self.scale,
            )
        for y in (-street.width / 2, street.width / 2):
            px, py = project(0, y)
            self._shape("line", (px, py, px + 600, py), fill=INK, width=2 * self.scale)
        for y in (-catalog.ROW / 2, catalog.ROW / 2):
            px, py = project(0, y)
            self._shape(
                "line",
                (px, py, px + 600, py),
                fill=GOLD,
                dash=(6, 4),
                width=2 * self.scale,
            )
        for x, label in ((100, "B"), (0, "A")):
            px, py = project(x, 0)
            self._shape(
                "oval",
                (px - 16, py - 16, px + 16, py + 16),
                fill=INK,
                outline=PAPER,
                width=2 * self.scale,
            )
            self._text(px, py, label, color=PAPER, size=12)
            outward = -1 if x == 0 else 1
            sx = px + outward * 58
            self._text(sx, py - 37, "JUNCTION " + label, size=9)
            phase = frame.get("green", {}).get(label)
            self._text(
                sx,
                py + 35,
                "EW GO"
                if phase == "horizontal"
                else "NS GO"
                if phase == "vertical"
                else "—",
                size=9,
            )
            for offset, axis in ((-8, "horizontal"), (8, "vertical")):
                self._shape(
                    "oval",
                    (sx + offset - 4, py - 4, sx + offset + 4, py + 4),
                    fill="#2d9c79" if phase == axis else RED,
                    outline=INK,
                )
        for y, direction in ((42, -1), (416, 1)):
            self._shape(
                "line", (126, y, 726, y), fill=MUTED, dash=(5, 5), width=self.scale
            )
            if not bypass:
                self._shape(
                    "rectangle",
                    (401, y - 7, 451, y + 7),
                    fill="#d7d3c8",
                    outline=INK,
                    width=2 * self.scale,
                )
                for x in range(405, 451, 12):
                    self._shape(
                        "line", (x, y + 5, x + 7, y - 5), fill=RED, width=3 * self.scale
                    )
            self._text(104, y, "←" if direction < 0 else "→", color=MUTED)
        self._text(738, 42, "OFF-BLOCK", anchor="w", color=MUTED, size=8)
        self._text(
            738, 416, "BYPASS" if bypass else "CLOSED", anchor="w", color=MUTED, size=8
        )
        for vehicle in frame.get("vehicles", []):
            point = vehicle_point(street, vehicle["link"], vehicle["progress"])
            if point is None or vehicle.get("crossing"):
                continue
            x, y = point
            tracked = vehicle["slot"] == slot
            length = 17 if vehicle["kind"] == "truck" else 11
            color = RED if vehicle.get("stopped") else PAPER
            self._shape(
                "rectangle",
                (x - length / 2, y - 4, x + length / 2, y + 4),
                fill=color,
                outline=CYAN if tracked else INK,
                width=(3 if tracked else 1) * self.scale,
            )
        self._text(
            22,
            435,
            "Gold dash 14 m ROW · Pale dots old 10 m edge · Amber land take · Red × removal",
            anchor="w",
            size=8,
            color=MUTED,
        )
        self._text(830, 435, "Schematic · east →", anchor="e", size=8, color=MUTED)
