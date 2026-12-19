"""Original illustrative bridge approach; all vehicle positions come from frames.

Map units have no real-world calibration. No upstream artwork is used.
"""

PAPER, ROAD, INK = "#f9faf5", "#344953", "#163842"
CYAN, GOLD = "#35e5eb", "#edc16a"
ORIGIN = (66.0, 240.0)
ZOOM = 1.44
LANES = {1: 0, 2: 24, 3: 48}


def road_point(x: float, y: float) -> tuple[float, float]:
    """One uniform affine projection, including intermediate lateral positions."""
    return ORIGIN[0] + x * ZOOM, ORIGIN[1] + y * ZOOM


def vehicle_bounds(vehicle: dict) -> tuple[float, float, float, float]:
    """Frames give the front bumper; the body extends upstream from it."""
    front, y = road_point(vehicle["x"], vehicle["y"])
    return front - vehicle["length"] * ZOOM, y - 5 * ZOOM, front, y + 5 * ZOOM


class ChoiceView:
    """Paint into the parent's reserved area without modifying simulation data."""

    def __init__(self, canvas, scale: float):
        self.canvas, self.scale = canvas, scale

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(value * self.scale for value in coords), tags="approach", **options
        )

    def _line(self, coords, color, width: float = 1, **options):
        return self._shape(
            "line", coords, fill=color, width=width * self.scale, **options
        )

    def _road_line(self, points, color, width: float = 1, **options):
        return self._line(
            [v for point in points for v in road_point(*point)], color, width, **options
        )

    def _text(self, x, y, text, size=10, color=INK, **options):
        self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale))),
            **options,
        )

    def _background(self):
        self._shape("rectangle", (0, 126, 1320, 433), fill="#dceef0", outline="")
        # Quiet water texture, broken beneath the deck rather than over traffic.
        for row, y in enumerate((151, 176, 204, 351, 378, 409)):
            for x in range(24 + row % 2 * 34, 1310, 97):
                self._line((x, y, x + 27, y), "#c4e1e4", 1)
        self._text(38, 147, "LANE LAB  /  SYNTHETIC BRIDGE APPROACH", 12, anchor="w")
        self._text(1280, 147, "Illustrative map units • travel →", 10, anchor="e")
        # Bridge piers and deck shadow.
        for x in (190, 527, 864, 1201):
            self._shape("rectangle", (x, 211, x + 12, 324), fill="#acc5c8", outline="")
        self._shape("rectangle", (59, 220, 1254, 296), fill="#a4bec2", outline="")
        self._shape("rectangle", (59, 215, 1254, 291), fill="#d4ded8", outline="")
        self._road_line(((0, 12), (820, 12)), ROAD, 48 * ZOOM)
        # Acceleration lane ends at exactly x350; no lane is painted beyond it.
        self._shape(
            "polygon",
            [
                v
                for p in ((0, 36), (0, 60), (275, 60), (350, 36))
                for v in road_point(*p)
            ],
            fill=ROAD,
            outline="",
        )
        # Branch meets the right lane at the legal retirement gate.
        self._road_line(((650, 24), (690, 59), (735, 78)), "#d4ded8", 29 * ZOOM)
        self._road_line(((650, 24), (690, 59), (735, 78)), ROAD, 24 * ZOOM)
        self._road_line(((0, -12), (820, -12)), GOLD, 2)
        self._road_line(((0, 36), (295, 36)), "#e8ede6", 1)
        self._road_line(((350, 36), (638, 36)), "#e8ede6", 1)
        self._road_line(((685, 36), (820, 36)), "#e8ede6", 1)
        self._road_line(((0, 60), (275, 60), (350, 36)), "#e8ede6", 2)
        for x in range(8, 815, 30):
            self._road_line(((x, 12), (x + 13, 12)), "#dce6e2", 1.4)
        for x in range(8, 287, 30):
            self._road_line(((x, 36), (x + 13, 36)), "#dce6e2", 1.4)
        for x in (90, 400, 760):
            for y in (0, 24):
                self._road_line(
                    ((x, y), (x + 22, y)),
                    "#7e949c",
                    2,
                    arrow="last",
                    arrowshape=tuple(v * self.scale for v in (6, 7, 3)),
                )
        self._road_line(
            ((210, 48), (235, 48)),
            "#7e949c",
            2,
            arrow="last",
            arrowshape=tuple(v * self.scale for v in (6, 7, 3)),
        )
        self._text(70, 194, "01  LEFT THROUGH", 10, anchor="w")
        self._text(70, 351, "03  FEEDER → MERGE", 10, anchor="w")
        self._text(590, 319, "MERGE END · 350", 9, anchor="w")
        self._text(985, 387, "RIGHT EXIT · 650", 10, anchor="w")
        self._text(1246, 194, "02  RIGHT THROUGH + EXIT", 10, anchor="e")
        self._text(
            38,
            420,
            "Cyan ring: driver 0    •    Dashed brackets: both lanes held    •    Red lamps: stopped",
            10,
            anchor="w",
        )

    def _vehicle(self, vehicle, focus):
        left, top, right, bottom = vehicle_bounds(vehicle)
        if right < 66:
            return
        selected = vehicle["slot"] == focus
        if len(vehicle.get("lanes", ())) > 1:
            for lane in vehicle["lanes"]:
                _, cy = road_point(0, LANES[lane])
                self._shape(
                    "rectangle",
                    (left - 2, cy - 12, right + 2, cy + 12),
                    outline=CYAN if selected else GOLD,
                    width=self.scale,
                    dash=tuple(max(1, round(v * self.scale)) for v in (3, 3)),
                )
        if selected:
            self._shape(
                "rectangle",
                (left - 4, top - 4, right + 4, bottom + 4),
                outline=CYAN,
                width=2 * self.scale,
            )
        self._shape(
            "rectangle",
            (left + 1, top + 2, right + 1, bottom + 2),
            fill="#1e343e",
            outline="",
        )
        truck = vehicle["kind"] == "truck"
        body = "#d4d9ca" if truck else "#e9ad65"
        if selected:
            body = "#b0f1ec"
        self._shape(
            "rectangle",
            (left, top, right, bottom),
            fill=body,
            outline="#152f3a",
            width=self.scale,
        )
        if truck:
            self._line((right - 10, top, right - 10, bottom), "#6f8588", 1)
        self._shape(
            "rectangle",
            (right - 7, top + 2, right - 3, bottom - 2),
            fill="#365d70",
            outline="",
        )
        lamp = "#ff6657" if vehicle.get("stopped") else "#8e4640"
        for y in (top + 1, bottom - 3):
            self._shape("rectangle", (left, y, left + 2, y + 2), fill=lamp, outline="")
        if selected:
            self._text((left + right) / 2, top - 13, "0", 10, color="#077581")

    def draw(self, frame, *, focus=0):
        self._background()
        for vehicle in frame["vehicles"]:
            self._vehicle(vehicle, focus)
