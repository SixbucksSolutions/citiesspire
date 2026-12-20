"""One queued merge, with independent Python and Rust leader searches."""

import argparse
import tkinter as tk
from textwrap import shorten

from choice_flow import MERGE_END
from demo_window import fit_demo
from loop_flow import LENGTH, OPEN_STEP, STEPS, STOP_X
from loop_playback import Playback
from loop_study import Study
from playtest_watch import start_for_window
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL, ReportCanvas

W, H, PANEL = 1320, 874, 830
MIST = "#eef3ee"
GOLD = "#ffd07a"
BLUE = "#a2c7ff"
RED = "#8a2817"
ROAD = "#334e59"
SEA = "#004d48"
CORAL = "#ff9380"
STOPS = (
    ("reserve", "Reserve"),
    ("queue", "Queue"),
    ("release", "Release"),
    ("exit", "Exits"),
    ("final", "Final"),
)


def lane_state(frame):
    car = next((v for v in frame["vehicles"] if v["slot"] == 0), None)
    if car is None:
        return "Exited" if 0 in frame["completed_slots"] else "Pending"
    return " + ".join(str(n) for n in car["lanes"])


def vehicle_x(x):
    return 92 + 642 * x / LENGTH


class LoopWindow(ReportCanvas):
    def __init__(self, root, *, study=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Merge lab")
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

    def speed(self, n):
        self.p.speed = n
        self.draw()

    def play(self):
        self.cancel()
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

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        step = self.p.step
        left = self.study.python.trial.frames[step]
        right = (
            self.study.rust.trial.frames[step] if step <= self.study.rust.end else None
        )
        self.text(23, 162, "One merge, two leader searches", 21, INK, True)
        self.text(
            805,
            162,
            f"Tick {step // STEPS}    /    Substep {step % STEPS}",
            15,
            TEAL,
            True,
            "e",
        )
        self.road(211, "Python lookup", left)
        self.road(394, "Rust lookup", right)
        for x, color, name in (
            (24, GOLD, "Car #0"),
            (152, BLUE, "Truck #1"),
            (304, PAPER, "Other cars"),
            (463, CORAL, "Stopped"),
            (609, CYAN, "Holds both lanes"),
        ):
            self.box(x, 539, 25, 16, NAVY)
            self.box(x + 2, 541, 21, 12, color)
            self.text(x + 33, 546, name, 14, INK, True)
        self.history()
        self.scorecard(left, right)
        self.proof()

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(208, 31, "Merge lab", 18, MINT)
        status = "Complete" if p.complete else "Running" if p.running else "Paused"
        self.text(369, 31, status, 17, GOLD, True)
        self.text(502, 31, f"Step {p.step} / {p.end}", 16, PAPER)
        label = "Replay" if p.complete else "Pause" if p.running else "Play"
        self.button(712, 14, 120, label, self.play, dark=True, active=True)
        for i, n in enumerate((1, 2, 4)):
            self.button(
                850 + i * 74,
                14,
                64,
                f"{n}×",
                lambda n=n: self.speed(n),
                dark=True,
                active=p.speed == n,
            )
        self.text(1294, 31, "←   Step   →", 15, PAPER, True, "e")
        self.box(0, 64, W, 68, MIST)
        self.button(24, 80, 103, "Start", lambda: self.seek(0), active=p.step == 0)
        for i, (phase, name) in enumerate(STOPS):
            step = self.study.holds[phase]
            self.button(
                137 + i * 135,
                80,
                125,
                name,
                lambda s=step: self.seek(s),
                active=step == p.step,
            )
        self.text(
            1293,
            98,
            "Same five arrivals    /    Fixed stop line    /    Seed 42",
            15,
            SLATE,
            True,
            "e",
        )

    def line(self, coords, color, width=2):
        self.view.create_line(
            *(self.px(n) for n in coords),
            fill=color,
            width=max(1, self.px(width)),
            joinstyle="round",
        )

    def road(self, y, title, frame):
        self.text(24, y, title, 17, TEAL, True)
        if frame is None:
            self.text(802, y, "No corresponding step", 15, RED, True, "e")
            return
        stop = vehicle_x(STOP_X)
        end = vehicle_x(LENGTH)
        taper = vehicle_x(MERGE_END)
        closed = frame["step"] < OPEN_STEP
        self.text(
            stop,
            y,
            "Closed" if closed else "Open",
            14,
            RED if closed else SEA,
            True,
            "center",
        )
        self.text(taper, y, "Lane 3 ends", 14, SLATE, True, "center")
        self.text(end, y, "Exit", 14, SLATE, True, "center")
        top = y + 24
        self.box(22, top, 784, 94, SOFT)
        self.box(22, top, 784, 47, ROAD)
        self.box(22, top, taper - 22, 94, ROAD)
        for xx in range(72, int(taper) - 16, 32):
            self.box(xx, top + 46, 16, 2, "#c1d1d4")
        for x in (425, 510):
            for h in (23, 70):
                self.line((x, top + h, x + 18, top + h), "#bfd1d6")
                self.line(
                    (x + 11, top + h - 5, x + 18, top + h, x + 11, top + h + 5),
                    "#bfd1d6",
                )
        self.box(stop - 1, top, 3, 94, CORAL if closed else MINT)
        self.box(end, top, 2, 47, PAPER)
        self.box(taper - 2, top + 47, 3, 47, GOLD)
        self.text(taper + 10, top + 70, "Merge into 2", 14, INK, True)
        self.text(39, top + 23, "2", 15, PAPER, True, "center")
        self.text(39, top + 70, "3", 15, PAPER, True, "center")
        for vehicle in frame["vehicles"]:
            front = vehicle_x(vehicle["x"])
            rear = vehicle_x(vehicle["x"] - vehicle["length"])
            cy = top + 23 + 47 * (vehicle["y"] - 24) / 24
            length = front - rear
            if len(vehicle["lanes"]) == 2:
                for center in (top + 23, top + 70):
                    self.box(rear - 2, center - 11, length + 4, 22, CYAN)
                    self.box(rear, center - 9, length, 18, ROAD)
            color = (
                GOLD
                if vehicle["slot"] == 0
                else BLUE
                if vehicle["kind"] == "truck"
                else PAPER
            )
            self.box(rear - 1, cy - 8, length + 2, 16, NAVY)
            self.box(rear, cy - 7, length, 14, color)
            self.box(front - 7, cy - 6, 3, 12, SLATE)
            if vehicle["kind"] == "truck":
                self.box(front - 12, cy - 7, 2, 14, NAVY)
            if vehicle["stopped"]:
                self.box(rear, cy - 7, 4, 14, CORAL)

    def history(self):
        # Raw stopped and pending counts, sampled at each discrete step.
        self.text(24, 597, "Queue history", 18, INK, True)
        self.text(
            806, 597, "Python    /    Stopped + waiting to enter", 14, SLATE, True, "e"
        )
        frames = self.study.python.trial.frames
        peak = max(1, frames[-1]["counts"]["peak"])

        def x(step):
            return 49 + 745 * step / self.p.end

        baseline = 731
        self.box(49, 630, x(OPEN_STEP) - 49, 101, "#f9e8d6")
        self.text(27, 633, str(peak), 14, INK, True)
        self.text(27, 730, "0", 14, INK, True)
        self.line((49, baseline, 794, baseline), SLATE, 1)
        previous = baseline
        points = []
        for frame in frames:
            current = baseline - 96 * frame["counts"]["queued"] / peak
            px = x(frame["step"])
            if current != previous or frame["step"] in (0, self.p.end):
                points.extend((px, previous, px, current))
            previous = current
        self.line(points, TEAL, 3)
        self.text(x(OPEN_STEP) + 10, 650, f"Opens at {OPEN_STEP}", 14, SLATE, True)
        self.line((x(self.p.step), 622, x(self.p.step), 740), RED, 2)
        self.text(49, 754, "Step 0", 14, SLATE)
        self.text(794, 754, f"Step {self.p.end}", 14, SLATE, False, "e")
        self.box(24, 785, 781, 66, MIST)
        self.text(40, 817, self.guidance(), 15, INK, True)

    def guidance(self):
        step = self.p.step
        h = self.study.holds
        if not self.study.result["passed"]:
            return "Comparison failed. Inspect the first difference before interpreting the runs."
        if step < h["reserve"]:
            return (
                "Truck #1 leads in lane 2. Car #0 enters from lane 3 and needs a gap."
            )
        if step < h["queue"]:
            return "Car #0 holds lanes 3 and 2. Each driver behind it must leave room."
        if step < OPEN_STEP:
            return "All five are stopped. Car #0 keeps both lanes and cannot slide sideways."
        if step < h["release"]:
            return "Traffic is moving again. The rear of car #0 still needs to clear lane 3."
        if step < h["exit"]:
            return "Car #0 has cleared lane 3. Each vehicle exits when its rear passes the gate."
        if step < self.p.end:
            return "Both lead vehicles have exited. Watch the three following cars clear the gate."
        return (
            "All five exited. Compare the gate steps for each vehicle across both runs."
        )

    def scorecard(self, left, right):
        x = PANEL + 22
        self.box(PANEL, 132, W - PANEL, 534, MIST)
        self.text(x, 164, "At this step", 21, INK, True)
        self.text(1294, 164, "Leader lookup", 14, SLATE, True, "e")
        self.box(x, 195, 445, 34, NAVY)
        for cx, name in ((x + 12, "Traffic"), (1110, "Python"), (1237, "Rust")):
            self.text(
                cx, 212, name, 15, PAPER, True, "w" if name == "Traffic" else "center"
            )

        def column(frame):
            if frame is None:
                return ["—"] * 6
            c = frame["counts"]
            return [
                c["queued"],
                c["queued"] - c["offmap"],
                c["offmap"],
                c["braking"],
                lane_state(frame),
                c["completed"],
            ]

        a, b = column(left), column(right)
        for i, key in enumerate(
            (
                "Queue",
                "Stopped on road",
                "Waiting to enter",
                "Braking events",
                "Car #0 lanes",
                "Exited",
            )
        ):
            y = 248 + 34 * i
            if i in (0, 4):
                self.box(x, y - 17, 445, 34, SOFT)
            self.text(x + 12, y, key, 15, INK, True)
            for xx, value in ((1110, a[i]), (1237, b[i])):
                self.text(
                    xx, y, str(value), 16, INK if a[i] == b[i] else RED, True, "center"
                )
        self.text(x, 469, "Exit step by vehicle", 17, INK, True)
        self.text(1110, 469, "Python", 14, SLATE, True, "center")
        self.text(1237, 469, "Rust", 14, SLATE, True, "center")
        self.box(x, 490, 445, 1, "#b8cec7")
        for j, trip in enumerate(self.study.python.trial.requests):
            slot = trip["slot"]
            y = 513 + 31 * j
            self.text(x + 12, y, f"{trip['kind'].title()} #{slot}", 15, INK, slot < 2)
            for xx, run in ((1110, self.study.python), (1237, self.study.rust)):
                step = run.exits.get(slot)
                done = step is not None and step <= self.p.step
                self.text(
                    xx,
                    y,
                    str(step) if done else "—",
                    15,
                    SEA if done else SLATE,
                    True,
                    "center",
                )

    def proof(self):
        r = self.study.result
        x = PANEL + 24
        self.box(PANEL, 666, W - PANEL, H - 666, NAVY)
        self.text(x, 698, "Full replay", 18, MINT, True)
        self.text(
            1294,
            698,
            "Matched" if r["passed"] else "Mismatch",
            16,
            MINT if r["passed"] else CORAL,
            True,
            "e",
        )
        for y, name, matched, total in (
            (742, "Committed steps", "matched", "total"),
            (777, "Leader queries", "matched_queries", "queries"),
        ):
            self.text(x, y, name, 16, PAPER)
            self.text(1294, y, f"{r[matched]:,} / {r[total]:,}", 18, PAPER, True, "e")
        first = r["first_difference"]
        if first:
            self.text(
                x,
                816,
                f"First difference    /    {first['stage']}    /    Step {first['step']}",
                14,
                CORAL,
                True,
            )
            self.text(
                x,
                844,
                shorten(first["field"].replace(".", " ."), width=42, placeholder="…"),
                14,
                PAPER,
            )
        else:
            self.text(
                x, 817, "Only the leader search switches to Rust.", 15, GOLD, True
            )
            self.text(x, 844, "Both runs use the same Python motion rules.", 15, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    # The small run and Rust compilation finish before we start the UI clock.
    study = Study()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    LoopWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
