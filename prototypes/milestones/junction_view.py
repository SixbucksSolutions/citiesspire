"""Twin overhead views of one intersection, drawn in the model's coordinates."""

from math import cos, radians, sin

import junction as j
from motion import PROFILES
from replay_demo import INK, NAVY, PAPER, TEAL

GOLD = "#ffbd4a"
ASPHALT = "#344d56"
BLUE = "#1853ce"
RED = "#b74327"
WHITE = "#ffffff"


class JunctionView:
    """Static street markings and live vehicle silhouettes on a shared canvas."""

    def __init__(self, canvas, x, y, scale):
        self.canvas = canvas
        self.x = x
        self.y = y
        self.scale = scale
        self.tag = "street"

    def coords(self, *values):
        return [
            round((self.y if i % 2 else self.x) + v * self.scale)
            for i, v in enumerate(values)
        ]

    def rect(self, x, y, right, bottom, fill, outline=""):
        self.canvas.create_rectangle(
            *self.coords(x, y, right, bottom), fill=fill, outline=outline, tags=self.tag
        )

    def line(self, *values, fill=WHITE, width=1, **options):
        self.canvas.create_line(
            *self.coords(*values),
            fill=fill,
            width=max(1, round(width * self.scale)),
            tags=self.tag,
            **options,
        )

    def text(self, x, y, label, size=14, color=INK):
        self.canvas.create_text(
            *self.coords(x, y),
            text=label,
            fill=color,
            font=("Segoe UI", -round(size * self.scale), "bold"),
            tags=self.tag,
        )

    def street(self):
        self.tag = "street"
        self.rect(0, 0, j.WIDTH, j.HEIGHT, "#dce8df")
        # Buildings sit behind the curb. The two views share the same geometry.
        for x, y, w, h in (
            (8, 9, 123, 44),
            (143, 9, 106, 44),
            (10, 64, 93, 63),
            (112, 65, 68, 62),
            (411, 8, 106, 67),
            (530, 8, 100, 67),
            (438, 86, 192, 41),
            (12, 274, 85, 74),
            (110, 274, 110, 74),
            (450, 263, 73, 85),
            (538, 263, 90, 85),
        ):
            self.rect(x + 4, y + 4, x + w + 4, y + h + 4, "#c4d4cc")
            self.rect(x, y, x + w, y + h, "#eee9db", "#c2c8b9")
            self.rect(x + 6, y + 6, x + w - 6, y + h - 6, "#f7f4e9", "#dfded1")
        for x, y in (
            (218, 84),
            (267, 50),
            (284, 98),
            (383, 94),
            (393, 44),
            (415, 66),
            (22, 258),
            (248, 317),
            (403, 307),
            (426, 277),
            (570, 102),
            (273, 334),
        ):
            for dx, dy, r, col in (
                (2, 3, 10, "#bfd2c6"),
                (0, 0, 9, "#86b296"),
                (-2, -2, 6, "#a2c7a5"),
            ):
                self.canvas.create_oval(
                    *self.coords(x + dx - r, y + dy - r, x + dx + r, y + dy + r),
                    fill=col,
                    outline="",
                    tags=self.tag,
                )
        # Curb, pavement, then lane-use markings.
        self.rect(0, 138, 640, 250, PAPER)
        self.rect(309, 0, 355, 146, PAPER)
        self.rect(0, 146, 640, 242, ASPHALT)
        self.rect(316, 0, 348, 149, ASPHALT)
        for x1, x2 in ((0, 300), (356, 640)):
            for y in (180, 184):
                self.line(x1, y, x2, y, fill="#e6c17a", width=2)
            self.line(x1, 150, x2, 150, fill="#acbfbe")
            self.line(x1, 238, x2, 238, fill="#acbfbe")
        self.line(0, 212, j.CUTOFF_X, 212, fill="#d7e6e1", dash=(11, 8))
        self.line(j.CUTOFF_X, 212, j.BOX[0], 212, width=2)
        self.line(356, 212, 640, 212, fill="#7d9599")
        self.rect(356, 189, 640, 210, "#425b63")
        for x in range(357, 628, 16):
            self.line(x, 207, x + 12, 192, fill="#607980")
        for x in (40, 142, 232, 406, 520, 607):
            self.line(x + 14, 164, x - 12, 164, fill="#c9dad8", width=2, arrow="last")
            self.line(x - 14, 224, x + 12, 224, fill="#c9dad8", width=2, arrow="last")
            if x < j.CUTOFF_X:
                self.line(
                    x - 14,
                    201,
                    x + 1,
                    201,
                    x + 1,
                    191,
                    fill=WHITE,
                    width=2,
                    arrow="last",
                )
        self.line(j.STOP_X + 10, 189, j.STOP_X + 10, 210, fill=PAPER, width=3)
        self.line(j.CUTOFF_X, 187, j.CUTOFF_X, 240, fill=GOLD, width=2, dash=(3, 4))
        self.line(j.CUTOFF_X, 238, j.CUTOFF_X, 265, fill="#ad7b24", width=2)
        self.text(j.CUTOFF_X, 278, "Lane lock", 13)
        self.text(80, 113, "← Priority", 13)
        self.text(550, 113, "Oncoming traffic", 13)
        self.text(561, 278, "Through →", 14)
        self.rect(108, 75, 187, 97, NAVY)
        self.text(147, 86, "Left only", 12, PAPER)
        self.line(155, 101, 189, 131, 207, 188, fill="#687e7d", dash=(3, 4))
        self.rect(*j.BOX, "", "#eacc7d")
        for i in range(12, 145, 16):
            start = max(0, i - 96)
            end = min(56, i)
            self.line(
                300 + start, 146 + i - start, 300 + end, 146 + i - end, fill="#807852"
            )
        self.line(332, 40, 332, 12, fill=WHITE, width=2, arrow="last")
        self.text(335, 278, "Keep clear", 13)
        self.line(326, 265, 326, 245, fill="#9e863b", dash=(3, 4))

    def vehicle(self, vehicle, tracked):
        x, y = vehicle["x"], vehicle["y"]
        angle = radians(vehicle["angle"])
        c, s = cos(angle), sin(angle)
        length = PROFILES[vehicle["kind"]].length
        h = length / 2

        def panel(lo, hi, top, bottom, fill):
            points = []
            for a, b in ((lo, top), (hi, top), (hi, bottom), (lo, bottom)):
                points.extend((x + a * c - b * s, y + a * s + b * c))
            self.canvas.create_polygon(
                *self.coords(*points), fill=fill, outline="", tags=self.tag
            )

        if tracked:
            self.canvas.create_oval(
                *self.coords(x - 12, y - 12, x + 12, y + 12),
                outline="#63c6ff",
                width=2,
                tags=self.tag,
            )
        panel(-h - 0.8, h + 0.8, -5, 5, NAVY)
        panel(
            -h,
            h,
            -4,
            4,
            BLUE if tracked else GOLD if vehicle["kind"] == "truck" else PAPER,
        )
        panel(h - 3, h - 1, -3, 3, "#a0e8ff" if tracked else "#769299")
        if vehicle["kind"] == "truck":
            panel(h - 5, h - 4, -4, 4, ASPHALT)
        if vehicle["speed"] == 0:
            for edge in (-4, 1):
                panel(-h - 1, -h + 1, edge, edge + 3, "#ff6048")

    def paint(self, frame):
        self.tag = "motion"
        if frame["blocked"]:
            self.rect(*j.BLOCK_EXTENT, "#86382f")
            for y in range(66, j.BLOCK_EXTENT[3] - 9, 11):
                self.line(320, y + 8, 344, y, fill=GOLD, width=4)
            self.rect(358, 8, 458, 34, RED)
            self.text(408, 21, "Exit full", 14, WHITE)
        else:
            self.rect(358, 8, 458, 34, TEAL)
            self.text(408, 21, "Exit open", 14, WHITE)
        target = None
        for vehicle in frame["vehicles"]:
            tracked = vehicle["slot"] == frame["target_slot"]
            self.vehicle(vehicle, tracked)
            if tracked:
                target = vehicle
        if target:
            x, y = target["x"], target["y"]
            if y < 160:
                tx, ty = x - 64, max(16, y)
                self.line(x - 12, y, tx + 24, ty, fill=BLUE, width=2)
            elif x < j.WIDTH - 12:
                tx, ty = min(x, 604), 321
                self.line(x, y + 12, tx, 257, fill=BLUE, width=2)
                self.line(tx, 291, tx, 315, fill=BLUE, width=2)
            else:
                return
            self.rect(tx - 28, ty - 11, tx + 28, ty + 11, BLUE)
            self.text(tx, ty, "Driver", 13, WHITE)
