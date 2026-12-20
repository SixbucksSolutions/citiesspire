"""Compare the same portable merge in Rust and Python, one movement step at a time."""

import argparse
import subprocess
import tkinter as tk

from demo_window import fit_demo
from native_merge_map import CAR, TRUCK, camera, overview, road
from native_merge_playback import Playback
from native_merge_study import Study
from playtest_watch import start_for_window
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, TEAL, ReportCanvas

W, H, LEFT = 1320, 874, 813
WASH = "#eef3ee"
GOLD = "#ffda86"
RED = "#832f1a"
TABS = (
    ("start", "Start"),
    ("yield", "Yield"),
    ("reserve", "Reserve"),
    ("release", "Release"),
    ("car", "Car exit"),
    ("truck", "Truck exit"),
    ("final", "Final"),
)
NOTES = {
    "start": (
        "Can the car enter lane 2?",
        "Press Play to watch the gap beside the truck.",
    ),
    "yield": (
        "The car yields and stays on the ramp.",
        "The vehicles overlap along the road in separate lanes.",
    ),
    "reserve": (
        "The car takes the opening ahead of the truck.",
        "Both lanes stay occupied while the car moves across.",
    ),
    "release": ("The car clears the ramp.", "The truck now follows the car in lane 2."),
    "car": ("The car’s rear clears the exit.", "The truck is still crossing the deck."),
    "truck": (
        "The truck’s rear clears the exit.",
        "The remaining drivers continue toward the exit.",
    ),
    "final": (
        "All ten trips have finished.",
        "Check replay compares the saved run with fresh runs.",
    ),
    "motion": (
        "Follow the two highlighted vehicles.",
        "The views share the same position and scale.",
    ),
}


def label(row, key):
    v = row.get(key)
    if key == "lanes":
        return " + ".join(map(str, v)) or "—"
    if v is None:
        return "—"
    if key in ("gap", "needed"):
        return f"{v:.4f}"
    if key == "owner":
        return "None" if v < 0 else f"Car {v}"
    return str(v) if v >= 0 else "—"


class NativeMergeWindow(ReportCanvas):
    def __init__(self, root, *, study=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Rust merge")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.timer = None
        self.study = Study() if study is None else study
        self.p = Playback(self.study, directory)
        self.p.speed = 2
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
            self.timer = self.root.after(28, self.advance)

    def check(self):
        self.cancel()
        self.p.running = False
        trace = self.p.trace
        try:
            if trace.turn_error or not trace.turn_path:
                raise OSError("Recording unavailable")
            self.proof = self.study.verify(trace.turn_path)
        except OSError, subprocess.SubprocessError, ValueError:
            self.proof = {
                "passed": False,
                "matched": 0,
                "total": len(self.study.records),
                "unavailable": True,
            }
        self.p.verified(self.proof)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        step = self.p.step
        sample = self.p.current
        self.controls()
        self.box(24, 149, 763, 51, NAVY)
        for x, color, name in (
            (44, CAR, "Car 0"),
            (176, TRUCK, "Truck 1"),
            (318, MINT, "Lane held"),
            (505, PAPER, "Other traffic"),
        ):
            self.box(x, 168, 22, 13, color)
            self.text(x + 34, 174, name, 15, PAPER, True)
        origin = camera(sample)
        road(self, sample, 216, origin, "Rust")
        road(self, self.study.python[step]["state"]["sample"], 404, origin, "Python")
        self.text(
            24,
            607,
            "Gap and required space use the positions before this step, in map units.",
            15,
            INK,
        )
        self.text(
            24,
            633,
            "A negative gap means the vehicles overlap lengthwise in separate lanes.",
            15,
            INK,
        )
        overview(self, sample, self.study.rust_values[step])
        self.details(step)

    def controls(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(207, 31, "Rust merge", 18, MINT)
        self.text(
            354,
            32,
            "Complete" if p.complete else "Running" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(465, 32, f"Step {p.step}   /   {p.end}", 16, PAPER)
        label = "Replay" if p.complete else "Pause" if p.running else "Play"
        self.button(683, 14, 117, label, self.play, dark=True, active=True)
        for i, n in enumerate((1, 2, 4)):
            self.button(
                816 + i * 78,
                14,
                67,
                f"{n}×",
                lambda n=n: self.set_speed(n),
                active=p.speed == n,
                dark=True,
            )
        self.button(
            1096, 14, 200, "Check replay", self.check, dark=True, active=p.complete
        )
        self.box(0, 64, W, 68, WASH)
        for i, (key, name) in enumerate(TABS):
            step = self.study.holds.get(key, 0)
            self.button(
                22 + i * 126,
                80,
                116,
                name,
                lambda s=step: self.seek(s),
                active=p.step == step,
            )
        self.text(
            1294, 98, "Rust simulation    /    Python reference", 15, SLATE, True, "e"
        )

    def details(self, step):
        x = LEFT + 24
        t = self.text
        self.box(LEFT, 132, W - LEFT, H - 132, WASH)
        t(x, 175, "Merge at step " + str(step), 21, INK, True)
        a, b = self.study.rust_values[step], self.study.python_values[step]
        for col, name in ((1122, "Rust"), (1241, "Python")):
            t(col, 219, name, 16, TEAL, True, "center")
        for i, (name, key) in enumerate(
            (
                ("Holds both lanes", "owner"),
                ("Car lanes", "lanes"),
                ("Gap before step", "gap"),
                ("Required to merge", "needed"),
                ("Fleet brake events", "brakes"),
                ("Car exit step", "car_exit"),
                ("Truck exit step", "truck_exit"),
                ("Trips finished", "completed"),
            )
        ):
            y = 262 + 42 * i
            equal = a.get(key) == b.get(key)
            if i % 2 == 0:
                self.box(x - 8, y - 20, 466, 40, PAPER)
            t(x, y, name, 16, INK)
            for col, row in ((1122, a), (1241, b)):
                t(col, y, label(row, key), 16, INK if equal else RED, True, "center")
        self.box(LEFT, 602, W - LEFT, H - 602, NAVY)
        result = self.proof if self.proof is not None else self.study.result
        heading, detail = NOTES[self.study.payload(step)["phase"]]
        if not self.study.result["passed"]:
            heading, detail = (
                "Reference mismatch",
                "Inspect the first differing record before interpreting this run.",
            )
        t(x, 645, heading, 17, PAPER, True)
        t(x, 682, detail, 15, PAPER)
        self.box(x, 725, 454, 1, SLATE)
        if result["passed"]:
            title = "Window replay" if self.proof is not None else "Full run"
            t(
                x,
                770,
                f"{title}    ·    {result['matched']} / {result['total']} identical records",
                18,
                MINT,
                True,
            )
            t(x, 812, "Rust and Python   ·   Byte-for-byte comparison", 15, PAPER)
        elif first := result.get("first"):
            t(
                x,
                770,
                f"First difference   ·   Record {first['record']}",
                18,
                GOLD,
                True,
            )
            t(x, 812, str(first["field"])[:52], 14, PAPER)
        else:
            t(
                x,
                770,
                "Could not verify replay"
                if result.get("unavailable")
                else "Reference check failed",
                18,
                GOLD,
                True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    study = Study()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    NativeMergeWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
