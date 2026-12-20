"""Trace a car from entry through the stopped queue and the final Rust gate."""

import argparse
import subprocess
import tkinter as tk

from demo_window import fit_demo
from native_queue_map import draw_map
from native_queue_playback import Playback
from native_queue_study import FOCUS, STEPS, Study, focus_body
from playtest_watch import start_for_window
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, TEAL, ReportCanvas

W, H, LEFT = 1320, 874, 778
WASH = "#eef3ee"
GOLD = "#ffda86"
RED = "#832f1a"
TABS = (
    ("start", "Start"),
    ("approach", "Approach"),
    ("queue", "Queue"),
    ("gate", "Gate"),
    ("exit", "Exit"),
    ("horizon", "Tick 60"),
    ("final", "Final"),
)


class NativeQueueWindow(ReportCanvas):
    def __init__(self, root, *, study=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Rust queue")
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
        self.speeds = [
            (i, body["speed"])
            for i, f in enumerate(self.study.frames)
            if (body := focus_body(f))
        ]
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
        f = self.p.current
        self.controls(f)
        draw_map(self, f, self.study.vehicles, FOCUS)
        self.live(f)
        self.chart()
        self.results()

    def controls(self, f):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(207, 31, "Rust queue", 18, MINT)
        self.text(
            354,
            32,
            "Complete" if p.complete else "Running" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(
            465, 32, f"Tick {f['tick']}   /   Step {f['substep']} of {STEPS}", 16, PAPER
        )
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

    def live(self, f):
        x = LEFT + 25
        self.box(LEFT, 132, W - LEFT, 240, WASH)
        self.text(x, 165, "On the road", 20, INK, True)
        self.text(
            1293,
            165,
            f"Seed {self.study.seed}    /    {len(self.study.vehicles)} trips",
            15,
            SLATE,
            True,
            "e",
        )
        for i, (name, count) in enumerate(
            (
                ("Requested", f["requested"]),
                ("In queue", f["queued"]),
                ("Exited", f["completed"]),
            )
        ):
            xx = x + 169 * i
            self.text(xx, 217, str(count), 30, TEAL, True)
            self.text(xx, 249, name, 15, INK)
        self.box(x, 278, 490, 1, "#b6cbc4")
        step = self.p.step
        holds = self.study.holds
        if step < self.speeds[0][0]:
            title = "Watch the I-280 approach"
            detail = "Car #233 enters at tick 15. Follow the gold ring."
        elif step < holds["queue"]:
            title = "Heading for the surface link"
            detail = "The dashed freeway is still closed."
        elif step == holds["queue"]:
            title = "Stopped in the surface queue"
            detail = "Watch the car brake and advance as spaces open."
        elif step < holds["gate"]:
            title = "Stop-and-go traffic"
            detail = "The bridge releases one vehicle per city tick."
        elif step == holds["gate"]:
            title = "One pixel from the exit"
            detail = "The gate is closed. Play advances one substep."
        elif step == holds["exit"]:
            title = "Car #233 has cleared the gate"
            detail = "The freeway is open. Two exit slots are available per tick."
        elif step < holds["horizon"]:
            title = "The bridge now has two exit slots per tick"
            detail = "More requests keep arriving through tick 60."
        elif step == holds["horizon"]:
            title = "End of the 60-tick reference"
            detail = f"{f['requested'] - f['completed']} trips remain. No more requests will arrive."
        elif step < self.p.end:
            title = "Clearing the remaining traffic"
            detail = "The same Rust run continues without new demand."
        else:
            title = "All trips accounted for"
            detail = "Check replay compares the window with fresh runs."
        self.text(x, 310, title, 18, INK, True)
        self.text(x, 343, detail, 15, SLATE)

    def chart(self):
        x = LEFT + 25
        self.text(x, 407, f"Car #{FOCUS} speed", 18, INK, True)
        self.text(1291, 407, "Map pixels per substep", 14, SLATE, False, "e")
        start = self.speeds[0][0]
        end = self.speeds[-1][0]
        top = max(v for _, v in self.speeds)
        w = 452

        def px(step):
            return x + 32 + (step - start) * w / (end - start)

        base = 540
        self.box(x + 32, 441, w, 99, WASH)
        self.text(x, 447, str(top), 14, SLATE)
        self.text(x, base, "0", 14, SLATE)

        def line(points, color, width):
            self.view.create_line(
                *(self.px(v) for v in points), fill=color, width=max(1, self.px(width))
            )

        line((px(start), base, px(end), base), SLATE, 1)
        pts = [
            n
            for i, v in self.speeds
            if i <= self.p.step
            for n in (px(i), base - v * 91 / top)
        ]
        if len(pts) >= 4:
            line(pts, TEAL, 2)
        if start <= self.p.step <= end:
            marker = px(self.p.step)
            line((marker, 434, marker, 547), RED, 2)
        self.text(x + 32, 563, "Tick 15", 13, SLATE)
        self.text(x + 32 + w, 563, "Tick 40", 13, SLATE, False, "e")

    def results(self):
        x = LEFT + 25
        self.box(LEFT, 593, W - LEFT, H - 593, NAVY)
        self.text(x, 626, "Full run    /    Rust vs Python", 18, MINT, True)
        for xx, title in (
            (x, "Checkpoint"),
            (1047, "Exited"),
            (1150, "Left"),
            (1260, "Turns"),
        ):
            self.text(xx, 670, title, 14, PAPER, True, "w" if xx == x else "center")
        study = self.study
        for i, (name, n) in enumerate(
            (("Reference", study.horizon), ("Final exit", len(study.records)))
        ):
            row = study.records[n - 1]
            waiting = row["state"]["counters"]["waiting"]
            completed = row["state"]["road_stats"]["completed"]
            yy = 709 + 36 * i
            self.text(x, yy, f"{name}   ·   {n}", 15, PAPER, True)
            for xx, v in ((1047, completed), (1150, waiting), (1260, n)):
                self.text(xx, yy, str(v), 16, PAPER, True, "center")
        self.box(x, 773, 490, 1, SLATE)
        result = self.proof if self.proof is not None else study.result
        if result["passed"]:
            title = "Window replay" if self.proof is not None else "Committed JSON"
            self.text(
                x,
                804,
                f"{title}   ·   {result['matched']} / {result['total']} identical turns",
                17,
                MINT,
                True,
            )
            self.text(
                x, 841, "Motion in Rust   ·   Independent Python comparison", 14, PAPER
            )
        elif first := result.get("first"):
            self.text(
                x, 804, f"First difference   ·   Tick {first['tick']}", 17, GOLD, True
            )
            self.text(x, 841, str(first["field"])[:54], 14, PAPER)
        else:
            self.text(
                x,
                804,
                "Could not verify replay"
                if result.get("unavailable")
                else "Reference check failed",
                17,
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
    NativeQueueWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
