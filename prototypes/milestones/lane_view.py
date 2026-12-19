"""Magnified view of the actual two-way roads and their editable lane paths."""

from math import hypot

from first_network import HALF_BOX, NAMES, offset, road
from first_terrain import relief
from first_view import ASPHALT, GOLD, RED, Roads
from lane_controls import ARMS, MOVEMENTS, Rules, endpoints
from lane_study import pose
from replay_demo import MINT, NAVY, PAPER, TEAL

WIDTH, HEIGHT = 828, 536
CENTER = (392, 292)
ZOOM = 2.84
COLORS = (MINT, "#ffce68")
APPROACHES = {"bridge": (213, 63), "us101": (215, 469), "i280": (106, 172)}
BASE = Rules()


def movements(arm):
    return tuple(key for key in MOVEMENTS if endpoints(key)[0] == arm)


def route_paths(hub, key, lane):
    """Neutral guide for a lane, even when the player closes it."""
    return BASE.connect(key, lane, lane).paths(key, lane, hub)


class JunctionView(Roads):
    def __init__(self, canvas, scale, hub):
        self.hub = hub
        origin = tuple(c - v * ZOOM for c, v in zip(CENTER, hub, strict=True))
        super().__init__(canvas, scale, origin, ZOOM)
        viewport = (
            -origin[0] / ZOOM,
            -origin[1] / ZOOM,
            round(WIDTH * scale),
            round(HEIGHT * scale),
        )
        self.image = relief(canvas, self.s, viewport)
        canvas.create_image(0, 0, image=self.image, anchor="nw")
        self.draw_roads()
        self.signature = None

    def caption(self, x, y, text, w, bg, fg=PAPER, size=14, h=28):
        s = self.scale
        self.canvas.create_rectangle(
            round((x - w / 2) * s),
            round((y - h / 2) * s),
            round((x + w / 2) * s),
            round((y + h / 2) * s),
            fill=bg,
            outline="",
            tags=self.tag,
        )
        self.canvas.create_text(
            round(x * s),
            round(y * s),
            text=text,
            fill=fg,
            font=("Segoe UI", -round(size * s), "bold"),
            tags=self.tag,
        )

    def draw_roads(self):
        for arm in ARMS:
            path = road(arm, self.hub)
            for width, color in (
                (37, "#adc0ac"),
                (35, "#f6edda"),
                (33, NAVY),
                (32, ASPHALT),
            ):
                self.stroke(path, width, color)
            for amount in (-15.5, 15.5):
                self.stroke(offset(path, amount), 0.35, "#d0dad6")
            for amount in (-8, 8):
                self.stroke(offset(path, amount), 0.35, "#b2c6cb", dash=(10, 10))
            for amount in (-0.65, 0.65):
                self.stroke(offset(path, amount), 0.4, "#f1c577")
        x, y = self.hub
        r = HALF_BOX
        self.box(x - r, y - r, x + r, y + r, ASPHALT, outline="#d9c479")
        for k in range(-48, 55, 12):
            for sign in (-1, 1):
                self.stroke(
                    (
                        (x + max(-r, k - r), y + sign * min(r, k + r)),
                        (x + min(r, k + r), y + sign * max(-r, k - r)),
                    ),
                    0.3,
                    "#586964",
                )

    def approach_at(self, x, y):
        for key, (cx, cy) in APPROACHES.items():
            if abs(x - cx) <= 75 and cy - 21 <= y <= cy + 41:
                return key
        for arm in ARMS:
            for lane in (1, 2):
                entry = route_paths(self.hub, movements(arm)[0], lane)[0]
                for d in range(0, 139, 5):
                    px, py = self.coords(*entry.at(entry.length - d))
                    if hypot(px / self.scale - x, py / self.scale - y) < 15:
                        return arm
        return None

    def signage(self, rules, active):
        if self.signature == (rules, active):
            return
        self.signature = rules, active
        self.tag = "markings"
        self.canvas.delete(self.tag)
        for arm in ARMS:
            selected = arm == active
            x, y = APPROACHES[arm]
            self.caption(
                x, y, NAMES[arm], 144, TEAL if selected else NAVY, size=17, h=35
            )
            control = rules.control(arm)
            self.caption(
                x,
                y + 30,
                control.upper(),
                98,
                {"stop": "#a73522", "priority": "#286449", "yield": "#92541c"}[control],
                size=12,
                h=23,
            )
            starts = []
            for lane in (1, 2):
                path = route_paths(self.hub, movements(arm)[0], lane)[0]
                starts.append(path.points[-1])
                # The dashed cyan line is the spillback detector.
                a, b = path.at(path.length - 44.5), path.at(path.length - 45.5)
                dx, dy = b[0] - a[0], b[1] - a[1]
                self.stroke(
                    ((a[0] - dy * 4, a[1] + dx * 4), (a[0] + dy * 4, a[1] - dx * 4)),
                    0.8,
                    "#74d8de",
                    dash=(4, 3),
                )
                if selected:
                    sample = tuple(path.at(path.length - d) for d in range(42, 0, -2))
                    self.stroke(sample, 5.8, "#26675d" if lane == 1 else "#776042")
                p = path.at(path.length - 32)
                x0, y0 = self.coords(*p)
                self.caption(
                    x0 / self.scale,
                    y0 / self.scale,
                    str(lane),
                    19,
                    COLORS[lane - 1] if selected else "#516e77",
                    NAVY if selected else PAPER,
                    13,
                    18,
                )
            (ax, ay), (bx, by) = starts
            self.stroke(
                (
                    (ax + (ax - bx) * 0.45, ay + (ay - by) * 0.45),
                    (bx + (bx - ax) * 0.45, by + (by - ay) * 0.45),
                ),
                1.25,
                RED if control == "stop" else PAPER,
            )

        for arm in (*[a for a in ARMS if a != active], active):
            for key in movements(arm):
                assigned = [rules.exit_lane(key, i) for i in (1, 2)]
                invalid = all(assigned) and assigned[0] >= assigned[1]
                for i, out in enumerate(assigned, 1):
                    if not out:
                        continue
                    _, box, departure = rules.paths(key, i, self.hub)
                    color = (
                        RED
                        if invalid
                        else COLORS[i - 1]
                        if arm == active
                        else "#879fa6"
                    )
                    points = box.points + (departure.at(4),)
                    if arm == active:
                        self.stroke(points, 2.6, NAVY)
                    self.stroke(
                        points,
                        1.5 if arm == active else 0.65,
                        color,
                        arrow="last",
                        arrowshape=tuple(round(self.s * n) for n in (3.5, 4, 1.7)),
                    )
                    if arm == active and out not in assigned[: i - 1]:
                        x0, y0 = self.coords(*departure.at(10))
                        self.caption(
                            x0 / self.scale,
                            y0 / self.scale,
                            str(out),
                            18,
                            color,
                            NAVY,
                            13,
                            18,
                        )

    def vehicle(self, rules, body, probe):
        a, b = pose(rules, self.hub, body)
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = hypot(dx, dy)
        ux, uy = dx / length, dy / length

        def section(lo, hi, width, color):
            self.stroke(
                ((a[0] + ux * lo, a[1] + uy * lo), (a[0] + ux * hi, a[1] + uy * hi)),
                width,
                color,
            )

        if probe or body["reserved"]:
            section(-1, length + 1, 8, "#fff538" if probe else MINT)
        section(0, length, 6.6, NAVY)
        truck = body["kind"] == "truck"
        section(0.3, length - 0.3, 5.8, GOLD if truck else PAPER)
        section(length - 3.8, length - 1.6, 4.8, "#406176")
        if truck:
            section(length - 5.2, length - 4.4, 5.8, NAVY)
        else:
            section(1.6, 3.1, 4.5, "#7596a2")
        if body["speed"] == 0:
            section(0.1, 1.1, 5.2, "#ff5835")

    def paint(self, study, active):
        rules = study.draft.rules
        self.signage(rules, active)
        self.tag = "traffic"
        self.canvas.delete(self.tag)
        frame = study.frame
        if study.dirty:
            self.caption(107, 28, "PREVIEW", 166, NAVY, MINT)
        else:
            for body in frame["vehicles"]:
                self.vehicle(rules, body, body["slot"] == 3)
        full = study.draft.blocked if study.dirty else frame["blocked"]
        if full or (not study.dirty and frame["one_space"]):
            for lane in (1, 2):
                path = route_paths(self.hub, "us101", lane)[-1]
                x, y = path.at(12 if full else 22)
                self.stroke(((x - 4, y), (x + 4, y)), 4, NAVY)
                self.stroke(((x - 4, y), (x + 4, y)), 3, RED if full else GOLD)
                self.stroke(((x - 4, y), (x + 4, y)), 2, PAPER, dash=(4, 4))
            self.caption(
                611,
                132,
                "BRIDGE EXIT FULL" if full else "ONE SPACE / LANE",
                175,
                "#a63620" if full else "#91521e",
            )
        if not study.dirty and frame["spilling"]:
            self.caption(137, 385, "QUEUE PAST DETECTOR", 212, "#a63620", size=13)
        self.readout(study)

    def readout(self, study):
        frame = study.frame
        driver = next((v for v in frame["vehicles"] if v["slot"] == 3), None)
        if "to_i280" in study.draft.rules.disconnected():
            status = "No legal route"
        elif study.dirty:
            status = "Preview"
        elif driver is None:
            status = "Missed turn" if frame["missed"] else "Arrived at I-280"
        elif driver["missed"]:
            status = "Missed · to US-101"
        elif driver["route"] == "to_us101":
            status = "Waiting for advice"
        elif driver["changing"]:
            status = f"Moving to lane {driver['in_lane']}"
        else:
            status = f"Lane {driver['in_lane']}  →  Exit {driver['out_lane']}"
        self.caption(685, 205, "CAR #3    /    I-280", 220, NAVY, "#fff538", 14, 34)
        self.caption(685, 239, status, 220, NAVY, PAPER, 16, 36)
        if not study.dirty:
            self.caption(
                685,
                290,
                f"Queued   {frame['queued']}     Peak   {frame['peak']}",
                220,
                NAVY,
                PAPER,
                14,
                32,
            )
            self.caption(
                685, 322, f"Sign stops   {frame['stops']}", 220, NAVY, PAPER, 14, 32
            )
            self.caption(
                685,
                354,
                f"Yield time   {frame['yields']:.2f}",
                220,
                NAVY,
                PAPER,
                14,
                32,
            )
