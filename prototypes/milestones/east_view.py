"""Original synthetic two-shore crossing; rendering never changes engine state."""

from dataclasses import dataclass

WATER = "#c9e6e8"
INK = "#173e49"
ROAD = "#344c58"
CYAN = "#16e4e5"
LANES = {1: 0, 2: 24, 3: 48}


@dataclass(frozen=True)
class Camera:
    """Uniform world projection; all longitudinal values are front positions."""

    start: float
    zoom: float

    def point(self, x: float, y: float = 0) -> tuple[float, float]:
        return 40 + (x - self.start) * self.zoom, 306 + y * self.zoom

    def visible(self, front: float, length: float = 0) -> bool:
        return front >= self.start and front - length <= self.start + 1240 / self.zoom


def camera_for(frame: dict, slot: int, camera: str) -> Camera:
    """Follow the actual selected pose, with deterministic pre/post-trip views."""
    if camera == "overview":
        return Camera(-25, 0.8)
    start = {"approach": -20, "deck": 485, "receiving": 875}
    if camera != "follow":
        return Camera(start.get(camera, -20), 1.8)
    selected = next((v for v in frame["vehicles"] if v["slot"] == slot), None)
    if selected is None:
        completed = slot in frame.get("completed_slots", ())
        events = frame.get("events", ())
        finished = completed or any(
            e.get("slot") == slot and e.get("event") == "complete" for e in events
        )
        return Camera(875 if finished else -20, 1.8)
    return Camera(max(-20, min(875, selected["x"] - 280)), 1.8)


class EastView:
    """Paint only the parent's crossing region. Parent clears the crossing tag."""

    def __init__(self, canvas, scale: float):
        self.canvas, self.scale = canvas, scale
        self.camera = Camera(-25, 0.8)

    def _shape(self, kind, coords, **options):
        return getattr(self.canvas, "create_" + kind)(
            *(v * self.scale for v in coords), tags="crossing", **options
        )

    def _text(self, x, y, text, size=10, color=INK, **options):
        return self._shape(
            "text",
            (x, y),
            text=text,
            fill=color,
            font=("Segoe UI", -max(1, round(size * self.scale))),
            **options,
        )

    def _line(self, coords, color, width: float = 1, **options):
        return self._shape(
            "line", coords, fill=color, width=width * self.scale, **options
        )

    def _world(self, kind, points, **options):
        # Clip the longitudinal projection to the reserved map viewport. World
        # details are horizontal or convex; their clipped edges stay under gutters.
        coords = []
        for x, y in points:
            px, py = self.camera.point(x, y)
            coords.extend((max(24, min(1296, px)), py))
        return self._shape(kind, coords, **options)

    def _roadline(self, points, color, width: float = 1, **options):
        self._world("line", points, fill=color, width=width * self.scale, **options)

    def _terrain(self):
        self._shape("rectangle", (0, 126, 1320, 555), fill="#f4f6ef", outline="")
        self._shape("rectangle", (24, 174, 1296, 474), fill=WATER, outline="")
        for row, y in enumerate((194, 224, 254, 409, 439, 462)):
            for x in range(45 + 29 * (row % 2), 1260, 91):
                self._line((x, y, x + 28, y), "#afd4d9")
        for points, color in (
            (
                (
                    (-500, -72),
                    (310, -72),
                    (342, -48),
                    (329, 3),
                    (355, 42),
                    (310, 93),
                    (-500, 93),
                ),
                "#d9e1c9",
            ),
            (
                (
                    (1320, -72),
                    (2100, -72),
                    (2100, 93),
                    (1312, 93),
                    (1273, 63),
                    (1298, 21),
                    (1270, -34),
                ),
                "#c5d8bd",
            ),
        ):
            self._world("polygon", points, fill=color, outline="#9fb5a7")
        # Small original park blocks on the east bank and warehouses to the west.
        for x in (20, 92, 164, 1390, 1460):
            if self.camera.visible(x, 32):
                self._world(
                    "rectangle", ((x - 32, -59), (x, -39)), fill="#abbeb0", outline=""
                )
        # Piers and cables are drawn behind the roadway and never over vehicles.
        for x in (470, 760, 1050, 1210):
            if self.camera.visible(x, 12):
                self._world(
                    "rectangle", ((x - 8, -27), (x + 8, 70)), fill="#97b5b8", outline=""
                )
        self._world("rectangle", ((380, -18), (1280, 42)), fill="#a4bcc0", outline="")
        for x in (620, 1030):
            if self.camera.visible(x, 10):
                self._roadline(((x - 135, -16), (x, -58), (x + 135, -16)), "#86a6aa", 2)
                self._world(
                    "rectangle",
                    ((x - 4, -59), (x + 4, -14)),
                    fill="#6c929b",
                    outline="",
                )
        self._world("rectangle", ((0, -14), (1500, 38)), fill="#dbe4dd", outline="")
        self._world("rectangle", ((0, -12), (1500, 36)), fill=ROAD, outline="")
        self._world(
            "polygon", ((0, 36), (0, 60), (275, 60), (350, 36)), fill=ROAD, outline=""
        )
        self._roadline(((0, -12), (1500, -12)), "#e5c16c", 2)
        self._roadline(((350, 36), (1500, 36)), "#ecf0e6", 1.4)
        self._roadline(((0, 60), (275, 60), (350, 36)), "#ecf0e6", 1.4)
        for x in range(0, 1490, 30):
            if self.camera.visible(x + 14, 14):
                self._roadline(((x, 12), (x + 14, 12)), "#cbd9d9", 1.3)
        for x in range(0, 280, 30):
            if self.camera.visible(x + 14, 14):
                self._roadline(((x, 36), (x + 14, 36)), "#cbd9d9", 1.3)
        for x, label in (
            (140, "ENTRY / FEEDER"),
            (350, "MERGE END · 350"),
            (830, "EASTBOUND DECK"),
            (1390, "FAR SHORE"),
        ):
            px, _ = self.camera.point(x)
            if 95 <= px <= 1220:
                self._text(px, 450, label, 10)
        self._text(40, 150, "EAST CROSSING  /  TWO SHORES, ONE JOURNEY", 12, anchor="w")
        self._text(1280, 150, "SYNTHETIC MAP  ·  EAST →", 10, anchor="e")

    def _vehicle(self, vehicle, slot):
        x, length = vehicle["x"], vehicle["length"]
        if not self.camera.visible(x, length):
            return
        front, cy = self.camera.point(x, vehicle["y"])
        rear = front - length * self.camera.zoom
        left, right = max(26, rear), min(1294, front)
        if right <= left:
            return
        top, bottom = cy - 5 * self.camera.zoom, cy + 5 * self.camera.zoom
        focus = vehicle["slot"] == slot
        for lane in (
            vehicle.get("lanes", ()) if len(vehicle.get("lanes", ())) > 1 else ()
        ):
            _, ly = self.camera.point(x, LANES[lane])
            self._shape(
                "rectangle",
                (
                    max(24, left - 3),
                    ly - 10 * self.camera.zoom,
                    min(1296, right + 3),
                    ly + 10 * self.camera.zoom,
                ),
                outline=CYAN if focus else "#e9c77b",
                dash=(3, 3),
                width=self.scale,
            )
        if focus:
            self._shape(
                "rectangle",
                (max(24, left - 4), top - 4, min(1296, right + 4), bottom + 4),
                outline=CYAN,
                width=2 * self.scale,
            )
        truck = vehicle["kind"] == "truck"
        self._shape(
            "rectangle",
            (left, top, right, bottom),
            fill="#e4e9da" if truck else "#edae67",
            outline="#173b48",
        )
        cab = max(left, right - min(8 * self.camera.zoom, (right - left) * 0.35))
        self._shape(
            "rectangle", (cab, top + 1, right, bottom - 1), fill="#5e889a", outline=""
        )
        if truck and right - left > 6:
            self._line((cab - 2, top, cab - 2, bottom), "#173b48")
        if vehicle.get("stopped"):
            self._line((left, top + 1, left, bottom - 1), "#ff655e", 2)
        if focus:
            self._text(
                (left + right) / 2, top - 16, f"{vehicle['kind'].upper()} #{slot}", 10
            )

    def _locator(self, frame):
        self._text(40, 497, "WHOLE JOURNEY", 9, anchor="w")
        x0, width = 190, 1050
        self._line((x0, 497, x0 + width, 497), "#a3b5b6", 5)
        self._line(
            (x0 + 380 / 1500 * width, 497, x0 + 1280 / 1500 * width, 497), "#739fa9", 5
        )
        for v in frame["vehicles"]:
            px = x0 + max(0, min(1500, v["x"])) / 1500 * width
            self._shape(
                "oval",
                (px - 3, 493, px + 3, 501),
                fill="#244e60" if v["kind"] == "truck" else "#bf743d",
                outline="",
            )
        left = x0 + max(0, self.camera.start) / 1500 * width
        right = (
            x0 + min(1500, self.camera.start + 1240 / self.camera.zoom) / 1500 * width
        )
        self._shape(
            "rectangle", (left, 487, right, 507), outline="#14898f", width=self.scale
        )
        self._text(
            40,
            536,
            "Cyan frame: selected trip  ·  Dashed brackets: both lanes held  ·  Locator: current camera extent",
            10,
            anchor="w",
        )

    def draw(self, frame, *, slot, camera):
        self.camera = camera_for(frame, slot, camera)
        self._terrain()
        for vehicle in frame["vehicles"]:
            self._vehicle(vehicle, slot)
        self._locator(frame)
