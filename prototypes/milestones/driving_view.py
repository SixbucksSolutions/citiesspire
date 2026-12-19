"""Compare positions, reserved lanes and trails from committed samples."""

from math import cos, hypot, radians, sin

from driving_study import HUB, scenario
from first_network import NAMES, offset, road
from first_view import ASPHALT, GOLD, RED, Roads
from lane_controls import ARMS, MOVEMENTS
from motion_cases import HORIZONS, LANES, MERGE_CLEAR
from replay_demo import MINT, NAVY, PAPER, TEAL

assert HUB is not None

WIDTH, HEIGHT = 602, 248


def lane_text(v):
    if v is None:
        return "Off map"
    if "occupied_lanes" in v:
        touching = " + ".join(map(str, v["occupied_lanes"]))
        held = " + ".join(map(str, v["lanes"]))
        return f"Body   {touching}      Reserved   {held}"
    if v["reserved"]:
        return f"Crossing   {v['in_lane']} → {v['out_lane']}"
    names = [f"{NAMES[arm]} {lane}" for arm, lane in v["lanes"]]
    return " + ".join(names) or "Crossing"


class Pane(Roads):
    """Both panes always use the same camera. Brake uses a closer crop."""

    def __init__(self, canvas, scale, pair, side):
        self.pair = pair
        self.replay = pair.right if side else pair.left
        self.street = pair.case not in HORIZONS
        if self.street:
            center = HUB
            self.rules = scenario(pair.case, side).rules
            zoom = 1.92
        else:
            center = (112, 212) if pair.case == "brake" else (155, 212)
            zoom = 2.75 if pair.case == "brake" else 1.44
        origin = (WIDTH / 2 - zoom * center[0], HEIGHT / 2 - zoom * center[1])
        super().__init__(canvas, scale, origin, zoom)
        self.canvas.delete("all")
        self.tracks = {}
        for f in self.replay.frames:
            for v in f["vehicles"]:
                self.tracks.setdefault(v["slot"], []).append(
                    (f["step"], (v["x"], v["y"]))
                )
        self.background()

    def label(self, x, y, text, fg=NAVY, bg=None, width=0, size=13):
        s = self.scale
        if bg:
            self.canvas.create_rectangle(
                (x - width / 2) * s,
                (y - 12) * s,
                (x + width / 2) * s,
                (y + 12) * s,
                fill=bg,
                outline="",
                tags=self.tag,
            )
        self.canvas.create_text(
            x * s,
            y * s,
            text=text,
            fill=fg,
            font=("Segoe UI", -round(size * s), "bold"),
            tags=self.tag,
        )

    def background(self):
        c = self.canvas
        c.configure(bg="#dce7d8")
        for x, y, r in (
            (41, 33, 16),
            (61, 38, 9),
            (328, 207, 14),
            (308, 216, 8),
            (101, 195, 9),
            (540, 29, 12),
            (554, 49, 14),
            (500, 208, 18),
            (32, 210, 17),
            (357, 19, 12),
        ):
            for delta, radius, col in (
                (3, r + 2, "#c1d3bf"),
                (0, r, "#91b59d"),
                (-2, r - 3, "#abc9a1"),
            ):
                c.create_oval(
                    *[
                        self.scale * v
                        for v in (
                            x + delta - radius,
                            y + delta - radius,
                            x + delta + radius,
                            y + delta + radius,
                        )
                    ],
                    fill=col,
                    outline="",
                    tags=self.tag,
                )
        if self.street:
            for arm in ARMS:
                path = road(arm, HUB)
                self.stroke(path, 37, PAPER)
                self.stroke(path, 34, NAVY)
                self.stroke(path, 32, ASPHALT)
                for n in (-8, 8):
                    self.stroke(offset(path, n), 0.55, "#9cafb5", dash=(6, 6))
                self.stroke(path, 1, "#e6c072")
            x, y = HUB
            self.box(x - 30, y - 30, x + 30, y + 30, ASPHALT, outline=GOLD)
            for d in range(-50, 60, 10):
                self.stroke(
                    (
                        (x + max(-30, d - 30), y + min(30, d + 30)),
                        (x + min(30, d + 30), y + max(-30, d - 30)),
                    ),
                    0.6,
                    "#5c7277",
                )
            for key in MOVEMENTS:
                for lane in (1, 2):
                    if self.rules.exit_lane(key, lane):
                        path = self.rules.paths(key, lane, HUB)[1]
                        highlight = key == "to_i280" and lane == 1
                        assert path.points is not None
                        self.stroke(
                            path.points,
                            2 if highlight else 0.8,
                            MINT if highlight else "#99acaf",
                            arrow="last",
                            arrowshape=(6, 7, 3),
                        )
            self.label(182, 24, "Bay Bridge", PAPER, NAVY, 100)
            self.label(130, 83, "I-280", PAPER, NAVY, 64)
            self.label(211, 217, "US-101", PAPER, NAVY, 80)
            return

        for width, col in ((56, PAPER), (52, NAVY), (48, ASPHALT)):
            self.stroke(((-100, 212), (420, 212)), width, col)
        self.stroke(((-100, 212), (420, 212)), 0.75, "#a5bbc3", dash=(8, 8))
        for lane, y in LANES.items():
            _, cy = self.coords(0, y)
            self.label(15, cy / self.scale, str(lane), PAPER, NAVY, 22)
        if self.pair.case == "merge":
            self.box(MERGE_CLEAR, 213, 400, 235, "#604f41", outline="")
            for x in range(MERGE_CLEAR, 360, 14):
                self.stroke(((x, 232), (x + 8, 216)), 2.4, GOLD)
            self.label(462, 195, "Lane ends", PAPER, NAVY, 103)
            self.label(147, 51, "Alternating release", TEAL)
        else:
            self.label(302, 27, "Brake to zero  ·  Hold  ·  Restart", TEAL)
            self.label(298, 218, "Dashed divider   /   24 units between lane centers")

    def pick(self, step, x, y):
        def distance(v):
            a, b = self.coords(v["x"], v["y"])
            return hypot(x - a, y - b)

        nearest = min(self.replay.frames[step]["vehicles"], key=distance, default=None)
        if nearest and distance(nearest) <= max(10, self.s * nearest["length"] * 0.65):
            return nearest["slot"]
        return None

    def draw_car(self, v, selected):
        x, y = v["x"], v["y"]
        a = radians(v["angle"])
        dx, dy = cos(a), sin(a)
        half = v["length"] / 2
        width = v["width"]
        focus = v["slot"] == selected

        def segment(start, end, w, color):
            self.stroke(
                ((x + dx * start, y + dy * start), (x + dx * end, y + dy * end)),
                w,
                color,
            )

        if focus or v.get("reserved"):
            segment(-half - 1.4, half + 1.4, width + 3, "#ffec64" if focus else MINT)
        segment(-half, half, width, NAVY)
        segment(
            -half + 0.4,
            half - 0.4,
            width - 1.1,
            GOLD if v["kind"] == "truck" else PAPER,
        )
        segment(half - 3.5, half - 1.7, width - 2.3, "#41677c")
        if not v["speed"]:
            segment(-half, -half + 1.5, width - 1, RED)

    def paint(self, step, selected):
        f = self.replay.frames[step]
        self.tag = "sample"
        self.canvas.delete(self.tag)
        if self.street and (f["blocked"] or f["one_space"]):
            for lane in (1, 2):
                path = self.rules.connect("us101", lane, lane).paths(
                    "us101", lane, HUB
                )[2]
                x, y = path.at(12 if f["blocked"] else 22)
                self.stroke(((x - 4, y), (x + 4, y)), 4.5, RED)
                self.stroke(((x - 4, y), (x + 4, y)), 2, PAPER, dash=(3, 3))
            self.label(
                463,
                43,
                "Exit full" if f["blocked"] else "One per lane",
                PAPER,
                "#b73f26",
                124,
            )
        for slot, path in self.tracks.items():
            pts = [
                p
                for i, p in path
                if i <= step and (not self.street or i > step - 32 or slot == selected)
            ]
            if len(pts) > 1:
                focus = slot == selected
                self.stroke(
                    pts, 1.2 if focus else 0.7, "#ffe175" if focus else "#9ad9cd"
                )
        target = None
        for v in f["vehicles"]:
            self.draw_car(v, selected)
            if v["slot"] == selected:
                target = v
        if target is not None:
            desc = lane_text(target)
        elif self.street and self.pair.case == "exit":
            desc = "Box clear" if f["owner"] is None else f"Crossing   #{f['owner']}"
        else:
            desc = "Off map"
        if self.street:
            self.label(
                482, 202, f"#{selected}   {desc}" if target else desc, PAPER, NAVY, 222
            )
        else:
            self.label(
                433, 28 if self.pair.case == "merge" else 55, desc, PAPER, NAVY, 236
            )
        return target
