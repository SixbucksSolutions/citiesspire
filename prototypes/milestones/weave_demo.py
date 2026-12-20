"""A one-step arrival change decides whether a driver can take a short exit."""

import argparse
import tkinter as tk
from math import atan2, cos, sin

from demo_window import fit_demo
from playtest_watch import start_for_window
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL, ReportCanvas
from weave_flow import FORK, LENGTH, MERGE_END
from weave_playback import Playback
from weave_study import CASES, Study, verify

W, H, PANEL = 1320, 874, 851
WASH = "#eef3ee"
LAND = "#e6ebdf"
ROAD = "#314955"
LINE = "#bed2d3"
SEA = "#004a43"
RUST = "#842d18"
GOLD = "#ffcb5a"
BLUE = "#9ccbf6"
PEACH = "#ffe3ce"
STOPS = (
    ("merge", "Merge"),
    ("decision", "Decision"),
    ("cutoff", "Cutoff"),
    ("fork", "Fork"),
    ("final", "Final"),
)
HEADINGS = {"open": "Open gap", "closed": "Tight gap"}
COLORS = {"open": TEAL, "closed": RUST}
ORIGIN = 75
SCALE = 1.04


def project(distance, lateral):
    """Schematic exit curves away, then continues parallel to the through road."""
    extra = max(0, distance - FORK)
    radius, bend = 140, 0.6
    half = radius * bend
    if extra <= half:
        angle = extra / radius
        dx, dy = radius * sin(angle), radius * (1 - cos(angle))
    elif extra <= 2 * half:
        angle = bend - (extra - half) / radius
        dx = radius * (2 * sin(bend) - sin(angle))
        dy = radius * (1 - 2 * cos(bend) + cos(angle))
    else:
        dx = 2 * radius * sin(bend) + extra - 2 * half
        dy = 2 * radius * (1 - cos(bend))
    weight = max(0, min(1, lateral / 24))
    return (
        ORIGIN + SCALE * (distance + weight * (dx - extra)),
        SCALE * (lateral + weight * dy),
    )


def point(row):
    return project(row["x"], row["y"])


def state_name(info):
    status = info["outcome"]
    if status == "committed":
        return "Exit lane" if info["lane"] == 2 else "Stay through"
    if status == "approaching" and info["lane"] is None:
        return "Waiting"
    return {
        "approaching": "Approach",
        "changing": "Changing",
        "exit": "Took exit",
        "missed": "Missed exit",
    }[status]


def display(value):
    return "—" if value is None else f"{value:.2f}"


class WeaveWindow(ReportCanvas):
    def __init__(self, root, *, study=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Exit lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.timer = None
        self.study = study if study is not None else Study()
        self.p = Playback(self.study, directory)
        self.proof = None
        self.reader = start_for_window(self.p.trace, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.step - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.step + 1))
        self.trails = {
            k: [
                (f["step"], point(v))
                for f in t.frames
                for v in f["vehicles"]
                if v["slot"] == 0
            ]
            for k, t in self.study.trials.items()
        }
        self.draw()

    def cancel(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.cancel()
        self.p.close()
        self.reader.set()
        self.root.destroy()

    def seek(self, step):
        self.cancel()
        self.p.seek(step)
        self.draw()

    def set_speed(self, n):
        self.p.speed = n
        self.draw()

    def play(self):
        self.cancel()
        if self.p.complete:
            self.proof = None
        self.p.play()
        self.refresh()

    def advance(self):
        self.timer = None
        self.p.advance()
        self.refresh()

    def refresh(self):
        self.draw()
        if self.p.running:
            self.timer = self.root.after(30, self.advance)

    def check(self):
        self.cancel()
        self.p.running = False
        trace = self.p.trace
        try:
            if trace.turn_error or not trace.turn_path:
                raise OSError("Recording unavailable")
            self.proof = verify(self.study.seed, trace.turn_path)
        except OSError:
            self.proof = {
                "passed": False,
                "matched": 0,
                "total": self.p.end + 1,
                "unavailable": True,
            }
        self.p.verified(self.proof)
        self.draw()

    def line(self, coords, color, width=2, *, dash=False):
        self.view.create_line(
            *(self.px(n) for n in coords),
            fill=color,
            width=max(1, self.px(width)),
            dash=(self.px(10), self.px(7)) if dash else (),
            joinstyle="round",
        )

    def polygon(self, points, color):
        self.view.create_polygon(
            *(self.px(n) for pt in points for n in pt), fill=color, outline=""
        )

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        sample = self.p.current
        self.text(24, 164, "Can car #0 reach the exit?", 21, INK, True)
        for x, label, color in (
            (362, "Car #0", GOLD),
            (479, "Lead truck #1", PAPER),
            (650, "Ramp truck #2", BLUE),
        ):
            self.box(x, 157, 21, 13, NAVY)
            self.box(x + 2, 159, 17, 9, color)
            self.text(x + 28, 163, label, 14, INK, True)
        self.road(199, "open", sample["open"])
        self.road(402, "closed", sample["closed"])
        self.speeds()
        self.evidence(sample)
        self.note()

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(210, 31, "Exit lab", 19, MINT)
        self.text(
            338,
            32,
            "Complete" if p.complete else "Running" if p.running else "Paused",
            17,
            GOLD,
            True,
        )
        self.text(471, 32, f"Step {p.step} / {p.end}", 16, PAPER)
        self.button(
            677,
            14,
            126,
            "Replay" if p.complete else "Pause" if p.running else "Play",
            self.play,
            dark=True,
            active=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                818 + i * 72,
                14,
                63,
                f"{n}×",
                lambda n=n: self.set_speed(n),
                dark=True,
                active=p.speed == n,
            )
        self.button(
            1096, 14, 200, "Check replay", self.check, dark=True, active=p.complete
        )
        self.box(0, 64, W, 68, WASH)
        self.button(24, 80, 111, "Start", lambda: self.seek(0), active=p.step == 0)
        for i, (key, label) in enumerate(STOPS):
            step = self.study.holds[key]
            self.button(
                145 + i * 138,
                80,
                128,
                label,
                lambda s=step: self.seek(s),
                active=p.step == step,
            )
        self.text(
            1295,
            98,
            f"Ramp arrival changes by one step     /     Seed {self.study.seed}",
            15,
            SLATE,
            True,
            "e",
        )

    def road(self, top, key, frame):
        driver = frame["driver"]
        color = COLORS[key]
        self.box(24, top - 9, 800, 191, LAND)
        self.box(24, top - 9, 800, 40, SOFT if key == "open" else PEACH)
        self.box(24, top - 9, 5, 40, color)
        self.text(42, top + 10, HEADINGS[key], 16, SEA if key == "open" else RUST, True)
        self.text(
            180,
            top + 10,
            f"Truck #2 enters at step {self.study.arrivals[key]}",
            15,
            INK,
        )
        self.text(805, top + 10, state_name(driver), 16, INK, True, "e")
        y = top + 72
        end = project(LENGTH, 0)[0]
        merge = project(MERGE_END, 0)[0]
        fork = project(FORK, 0)[0]
        cutoff = project(self.study.trials[key].cutoff, 0)[0]
        # Diagram labels sit on solid ground outside moving traffic.
        self.text(44, top + 45, "ON-RAMP MERGE", 12, SLATE, True)
        self.text(
            (merge + fork) / 2, top + 45, "EXIT WINDOW", 12, SLATE, True, "center"
        )
        self.text(803, top + 45, "THROUGH", 12, SLATE, True, "e")
        self.box(24, y - 13, end - 24, 26, ROAD)
        self.box(24, y + 12, fork - 24, 26, ROAD)
        self.box(24, y + 37, merge - 24, 26, ROAD)
        path = [project(s, 24) for s in range(FORK, LENGTH + 1, 2)]
        self.line([n for xx, dy in path for n in (xx, y + dy)], ROAD, 26)
        self.line((24, y - 13, end, y - 13), GOLD, 2)
        self.line((24, y + 12, fork, y + 12), LINE, 1, dash=True)
        self.line((24, y + 37, merge, y + 37), LINE, 1, dash=True)
        self.line((merge, y - 14, cutoff, y - 14), TEAL, 4)
        for x in (merge, cutoff, fork):
            self.line((x, y - 20, x, y - 13), INK, 2)
        self.line((merge, y + 37, merge, y + 63), GOLD, 2)
        self.line((cutoff, y - 11, cutoff, y + 37), GOLD, 2, dash=True)
        for xx in (233, 320, 548, 662):
            for cy in [y, y + 25] if xx < fork else [y]:
                self.line((xx, cy, xx + 18, cy), LINE, 1)
                self.line((xx + 13, cy - 4, xx + 18, cy, xx + 13, cy + 4), LINE, 1)
        for cy, n in ((y, "1"), (y + 25, "2"), (y + 50, "3")):
            self.text(34, cy, n, 13, PAPER, True, "center")
        self.text(44, top + 157, "Lane 3 merges into 2", 13, SLATE, True)
        self.text(merge - 8, top + 157, "Merge ends", 13, INK, True, "e")
        self.text(cutoff + 4, top + 134, "Last start", 13, INK, True, "center")
        self.line((cutoff, y + 40, cutoff, top + 124), SLATE, 1)
        self.text(fork, top + 157, "Fork", 13, INK, True, "center")
        self.line((fork, y + 40, fork, top + 146), SLATE, 1)
        self.text(804, top + 157, "EXIT", 13, INK, True, "e")
        trail = [
            n
            for s, (xx, dy) in self.trails[key]
            if s <= self.p.step
            for n in (xx, y + dy)
        ]
        if len(trail) >= 4:
            self.line(trail, GOLD, 3)
        for v in frame["vehicles"]:
            self.vehicle(v, y)

    def vehicle(self, v, y):
        x = v["x"]
        center = x - v["length"] / 2
        cx, dy = project(center, v["y"])
        cy = y + dy
        left = project(center - 1, v["y"])
        right = project(center + 1, v["y"])
        angle = atan2(right[1] - left[1], right[0] - left[0])
        length = v["length"] * SCALE

        def rect(front, back, half_width, color):
            self.polygon(
                [
                    (
                        cx + a * cos(angle) - b * sin(angle),
                        cy + a * sin(angle) + b * cos(angle),
                    )
                    for a, b in (
                        (front, -half_width),
                        (back, -half_width),
                        (back, half_width),
                        (front, half_width),
                    )
                ],
                color,
            )

        if v["target"] is not None:
            for lane in v["lanes"]:
                _, lateral = project(center, (lane - 1) * 24)
                ry = y + lateral
                self.box(cx - length / 2 - 2, ry - 9, length + 4, 18, CYAN)
                self.box(cx - length / 2, ry - 7, length, 14, ROAD)
        fill = (GOLD, PAPER, BLUE)[v["slot"]]
        half = length / 2
        rect(half + 1, -half - 1, 7, NAVY)
        rect(half, -half, 6, fill)
        if v["kind"] == "truck":
            rect(half - 7, half - 9, 6, NAVY)
        rect(half - 2, half - 4, 4, SLATE)
        rect(1 - half, -half, 5, "#ef785b")

    def speeds(self):
        self.text(24, 618, "Car #0 speed", 18, INK, True)
        self.text(
            824,
            618,
            "Map units per step    /    Dots mark braking onset",
            14,
            SLATE,
            True,
            "e",
        )

        def chart_x(step):
            return 135 + 656 * step / self.study.end

        for key, y in (("open", 686), ("closed", 751)):
            self.text(24, y - 23, HEADINGS[key], 14, COLORS[key], True)
            self.box(135, y - 47, 656, 48, WASH)
            self.line((135, y, 791, y), LINE, 1)
            self.text(813, y - 42, "3.5", 12, SLATE, False, "center")
            self.text(813, y, "0", 12, SLATE, False, "center")
            points = []
            last = 0
            for step, v in enumerate(self.study.probes[key]):
                if step > self.p.step:
                    break
                if v["speed"] is None:
                    continue
                x = chart_x(step)
                height = y - 45 * v["speed"] / 3.5
                points.extend((x, height))
                if v["brake_events"] > last:
                    self.box(x - 4, height - 4, 8, 8, NAVY)
                    last = v["brake_events"]
            if len(points) >= 4:
                self.line(points, COLORS[key], 2)
        cursor = chart_x(self.p.step)
        self.line((cursor, 634, cursor, 756), NAVY, 1)
        self.text(135, 770, "0", 13, SLATE)
        self.text(791, 770, f"Step {self.study.end}", 13, SLATE, False, "e")

    def evidence(self, sample):
        x = PANEL + 23
        self.box(PANEL, 132, W - PANEL, 505, WASH)
        self.text(x, 165, "Can car #0 enter lane 2?", 20, INK, True)
        decision = self.study.holds["decision"]
        self.text(
            x, 202, f"Front gap at step {decision}    /    Before movement", 15, SLATE
        )
        a, b = (self.study.trials[k].holds[0] for k in CASES)
        if self.p.step < decision:
            for i, key in enumerate(CASES):
                y = 249 + i * 58
                self.text(x, y, HEADINGS[key], 15, INK, True)
                self.box(x + 114, y - 8, 205, 16, SOFT)
                self.text(1290, y, "—", 15, SLATE, True, "e")
            self.text(x, 354, "Waiting for the end of the merge.", 15, SLATE, True)
        else:
            # Match both rows to one physical scale. The model checks both
            # neighbors. These runs have no following vehicle on lane 2.
            scale = 202 / max(a["front_gap"], b["front_gap"], a["front_required"])
            for i, (key, gap) in enumerate(zip(CASES, (a, b), strict=True)):
                y = 249 + i * 58
                self.text(x, y, HEADINGS[key], 15, INK, True)
                self.box(x + 114, y - 8, 205, 16, SOFT)
                self.box(x + 114, y - 8, scale * gap["front_gap"], 16, COLORS[key])
                marker = x + 114 + scale * gap["front_required"]
                self.line((marker, y - 15, marker, y + 15), NAVY, 3)
                self.text(
                    1290, y, display(gap["front_gap"]), 18, COLORS[key], True, "e"
                )
            self.text(
                x,
                354,
                f"Required   {a['front_required']:.2f} units     /     Rear clear",
                15,
                INK,
                True,
            )
        self.box(x, 381, 423, 1, "#b8cec7")
        self.text(x, 410, "Car #0 now", 17, INK, True)
        for key, cx in (("open", 1113), ("closed", 1237)):
            self.text(cx, 410, HEADINGS[key], 14, COLORS[key], True, "center")
        for i, title in enumerate(
            ("Lanes held", "Speed", "Following gap", "Brake events", "Left map")
        ):
            self.text(x, 451 + 36 * i, title, 15, INK)
        for key, cx in (("open", 1113), ("closed", 1237)):
            info = sample[key]["driver"]
            count = sample[key]["counts"]["completed"]
            values = (
                " + ".join(map(str, info["lanes"])) or "—",
                display(info["speed"]),
                display(info["gap"]),
                str(info["brake_events"]),
                f"{count} / {len(self.study.trials[key].requests)}",
            )
            for i, value in enumerate(values):
                self.text(cx, 451 + 36 * i, value, 16, INK, True, "center")
        self.box(PANEL, 637, W - PANEL, H - 637, NAVY)
        self.text(x, 673, "Requested    /    Exit", 18, MINT, True)
        for i, key in enumerate(CASES):
            self.text(x, 717 + 40 * i, HEADINGS[key], 16, PAPER)
            self.text(
                1292,
                717 + 40 * i,
                state_name(sample[key]["driver"]),
                17,
                GOLD,
                True,
                "e",
            )
        self.box(x, 790, 423, 1, SLATE)
        proof = self.proof
        if proof is None:
            label = "Check replay compares the recorded steps."
        elif proof["passed"]:
            label = f"Replay matched   {proof['matched']} / {proof['total']} steps"
        elif proof.get("unavailable"):
            label = "Replay unavailable. Check the trace file."
        else:
            label = f"First difference at step {proof['matched']}"
        self.text(
            x, 830, label, 15, MINT if proof is None or proof["passed"] else GOLD, True
        )

    def note(self):
        h = self.study.holds
        step = self.p.step
        if step < h["merge"]:
            text = "Watch the blue truck merge from lane 3. It arrives one step later below."
        elif step < h["decision"]:
            text = (
                "Car #0 has braked behind the lead truck. Watch for the first gap test."
            )
        elif step < h["cutoff"]:
            text = (
                "Above, cyan outlines reserve two lanes. Below, the gap is too short."
            )
        elif step < h["fork"]:
            text = "The last start point has passed. The lower car must stay in lane 1."
        elif step < self.study.end:
            text = "The gold trail shows which branch each car took. Lane 1 continues straight."
        else:
            text = "All vehicles left the map. Only the upper car reached the requested exit."
        self.box(24, 797, 800, 54, SOFT)
        self.text(41, 823, text, 15, INK, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    WeaveWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
