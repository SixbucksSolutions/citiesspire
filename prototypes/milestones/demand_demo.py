"""Interactive trip generation experiment. Run directly with Python 3.15."""

import argparse
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from crossing_playback import deck_frame
from demand_playback import DemandPlayback
from demand_replay import verify
from demand_study import CASES, LABELS, NAMES, PURPOSES, STEPS, TICKS, WINDOWS, Study
from demand_view import DemandView
from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, TEAL

WIDTH, HEIGHT = 1320, 862
GOLD = "#ffc65a"
SLATE = "#244652"
SOFT = "#deebe5"
LIGHT = "#eff3ed"
LAVENDER = "#9474ac"
ACCENT = {"commute": TEAL, "shop": LAVENDER, "freight": "#b66a24"}
LOCATION = {
    "base": "Original sites",
    "jobs": "Jobs moved north",
    "freight": "Freight moved north",
}
ROADS = {"gate": "Golden Gate", "bay": "Bay Bridge", None: "No route"}


class DemandWindow:
    def __init__(self, root, seed=42, *, study=None):
        self.root = root
        root.title("CitiesSpire  ·  Trip demand")
        root.resizable(False, False)
        self.scale = fit_demo(root, WIDTH, HEIGHT)
        self.view = tk.Canvas(
            root,
            width=self.px(WIDTH),
            height=self.px(HEIGHT),
            bg=PAPER,
            highlightthickness=0,
        )
        self.view.pack(expand=True)
        self.box(0, 0, WIDTH, HEIGHT, NAVY)
        self.text(660, 393, "CitiesSpire", 30, MINT, True, "center")
        self.text(
            660,
            444,
            "Replaying the same requests with three site layouts…",
            18,
            PAPER,
            False,
            "center",
        )
        root.update_idletasks()
        self.study = study or Study(seed)
        self.p = DemandPlayback(self.study)
        self.reader = start_for_window(self.p.trace, window=self)
        self.map = DemandView(self.view, self.scale)
        self.map.canvas.place(x=0, y=self.px(125))
        self.timer = None
        self.poll = None
        self.speed = 2
        self.buttons = []
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.checked = None
        self.message = ""
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        for k, rate in enumerate((1, 2, 4), 1):
            root.bind(str(k), lambda _, r=rate: self.rate(r))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def px(self, x):
        return round(x * self.scale)

    def box(self, x, y, w, h, color):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            outline="",
            fill=color,
        )

    def text(
        self,
        x,
        y,
        label,
        size=15,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            anchor=anchor,
            text=label,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            fill=color,
        )

    def button(self, x, y, w, label, action, *, dark=False, active=False, h=36):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, action))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        if 880 <= x <= 1290 and 345 <= y <= 377:
            self.seek(round((x - 880) / 410 * self.p.run.end))
            return
        for a, b, c, d, action in self.buttons:
            if a <= x < c and b <= y < d:
                action()
                return

    def stop_timer(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop_timer()
        if self.poll:
            self.root.after_cancel(self.poll)
        self.p.finish("window_close")
        self.reader.set()
        self.executor.shutdown(wait=True)
        self.root.destroy()

    def toggle(self):
        self.stop_timer()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(33, self.pulse)

    def rate(self, n):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / n
        self.speed = n
        self.draw()

    def pulse(self):
        self.timer = None
        p = self.p
        if not p.running:
            return
        elapsed = (time.perf_counter() - self.anchor) * self.speed
        if elapsed >= 1:
            self.anchor += int(elapsed) / self.speed
            p.seek(p.tick + int(elapsed), guided=True)
            self.draw()
        else:
            self.diagram(deck_frame(p.run.measurement, p.tick, elapsed))
        if p.running:
            self.timer = self.root.after(33, self.pulse)

    def select(self, case):
        if self.p.run.case == case:
            return
        self.stop_timer()
        self.p.select(case)
        self.draw()

    def seek(self, tick):
        self.stop_timer()
        self.p.seek(tick)
        self.draw()

    def focus(self, group, n=0):
        self.p.focus(group, n)
        self.draw()

    def find(self, changed=False):
        if changed and self.p.run.case == "base":
            self.select("freight" if self.p.purpose == "freight" else "jobs")
        if changed and not self.p.switcher():
            return
        tick = self.p.deck_tick()
        if tick is not None:
            self.seek(tick)

    def check(self):
        if self.future:
            return
        self.seek(self.p.run.end)
        trace = self.p.trace
        self.checked = trace.run_id
        if trace.turn_error or trace.error or not trace.turn_path:
            self.message = "Trace unavailable. Check local storage."
            self.draw()
            return
        self.message = "Replaying without the map…"
        self.future = self.executor.submit(verify, trace.turn_path)
        self.poll_check()

    def poll_check(self):
        assert self.future is not None
        self.poll = None
        if not self.future.done():
            self.poll = self.root.after(100, self.poll_check)
        else:
            future, self.future = self.future, None
            try:
                result = future.result()
                self.message = (
                    f"{result['matched']} records matched, including trip measures."
                    if result["identical"]
                    else f"Mismatch at tick {result['first_difference']['tick']}. Evidence saved."
                )
            except OSError, ValueError, RuntimeError:
                self.message = "Unable to verify this recording."
        self.draw()

    def diagram(self, frame):
        p = self.p
        trip = {**p.trip, "lane": p.run.lanes.get(p.identity, 1)}
        self.map.draw(
            p.run.sites, frame, trip, p.run.measurement.routes.get(p.identity)
        )

    def draw(self):
        self.view.delete("all")
        self.buttons = []
        p = self.p
        self.box(0, 0, WIDTH, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.box(24 + 10 * i, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(220, 32, "Trip demand", 18, MINT)
        status = "Running" if p.running else "Complete" if p.complete else "Paused"
        self.text(391, 32, status, 16, MINT if p.running else GOLD, True)
        self.text(507, 32, f"Tick {p.tick} / {p.run.end}", 16, PAPER)
        self.button(
            673,
            14,
            105,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.toggle,
            dark=True,
            active=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                790 + i * 60,
                14,
                53,
                f"{n}×",
                lambda r=n: self.rate(r),
                dark=True,
                active=n == self.speed,
            )
        self.button(985, 14, 97, "Start", lambda: self.seek(0), dark=True)
        self.button(
            1091,
            14,
            91,
            f"Tick {TICKS}",
            lambda: self.seek(TICKS),
            dark=True,
            active=p.tick == TICKS,
        )
        self.button(
            1191,
            14,
            107,
            "Final",
            lambda: self.seek(p.run.end),
            dark=True,
            active=p.complete,
        )
        self.box(0, 64, 850, 61, LIGHT)
        for i, case in enumerate(CASES):
            self.button(
                21 + 202 * i,
                76,
                191,
                NAMES[case],
                lambda c=case: self.select(c),
                active=case == p.run.case,
            )
        self.text(829, 94, "Same roads & signals", 14, MUTED, True, "e")
        self.diagram(p.frame)
        self.box(850, 64, 470, HEIGHT - 64, LIGHT)
        self.box(850, 64, 1, HEIGHT - 64, LINE)
        self.windows()
        self.table()
        self.detail()

    def windows(self):
        p = self.p
        self.text(878, 98, LOCATION[p.run.case], 22, INK, True)
        self.text(1290, 98, f"Seed {p.run.seed}", 14, TEAL, True, "e")
        self.text(879, 136, "Departure windows", 16, INK, True)
        self.text(
            1290,
            136,
            f"{len(p.run.by_id)} requests   ·   Ticks 0–42",
            14,
            MUTED,
            False,
            "e",
        )
        for i, key in enumerate(PURPOSES):
            count, a, b, _ = WINDOWS[key]
            y = 170 + i * 42
            self.text(879, y, f"{LABELS[key]}   {count}", 15, ACCENT[key], True)
            self.box(1014, y - 12, 276, 24, "#dfe6e0")
            x = 1014 + 276 * a / 42
            width = 276 * (b - a) / 42
            self.box(x, y - 12, width, 24, ACCENT[key])
            self.text(x + width / 2, y - 1, f"{a} to <{b}", 13, PAPER, True, "center")
        if p.tick < 42:
            self.box(1014 + 276 * p.tick / 42, 155, 2, 114, NAVY)
        self.text(
            879,
            292,
            "The same requests depart at the same times in every plan.",
            14,
            MUTED,
        )
        self.box(879, 311, 411, 1, LINE)
        self.text(879, 334, "Playback", 16, INK, True)
        self.text(1290, 334, "Click the timeline to seek", 14, MUTED, False, "e")
        self.box(880, 357, 410, 7, "#ccd9d4")
        self.box(880, 357, 410 * p.tick / p.run.end, 7, TEAL)
        self.box(880 + 410 * TICKS / p.run.end, 352, 2, 17, INK)
        self.box(877 + 410 * p.tick / p.run.end, 351, 6, 19, TEAL)
        f = p.frame["by_purpose"]["all"]
        for i, (key, title) in enumerate(
            (
                ("completed", "Finished"),
                ("unfinished", "Unfinished"),
                ("unserved", "No route"),
            )
        ):
            x = 882 + i * 142
            self.text(x, 401, str(f[key]), 24, INK, True)
            self.text(x, 429, title, 14, MUTED)
        self.text(
            879,
            466,
            "Play pauses at tick 90. Final follows the last trip.",
            15,
            TEAL,
            True,
        )

    def table(self):
        p = self.p
        self.box(0, 493, 850, 1, LINE)
        original = self.study.base.snapshot(
            self.study.base.end if p.complete else p.tick
        )
        self.text(21, 519, "Outcomes by purpose", 19, INK, True)
        time_label = "All trips finished" if p.complete else f"Through tick {p.tick}"
        self.text(
            828,
            519,
            f"{time_label}    ·    Select a purpose to follow its trips",
            14,
            MUTED,
            False,
            "e",
        )
        self.box(19, 542, 813, 30, NAVY)
        self.text(28, 557, "Purpose", 13, PAPER, True)
        self.text(143, 557, "Plan", 13, PAPER, True)
        columns = (301, 390, 476, 548, 611, 680, 752, 820)
        for x, label in zip(
            columns,
            ("Bay / Gate", "Wait", "Spill", "Late", "Done", "Left", "No route", "Mean"),
            strict=True,
        ):
            self.text(x, 557, label, 13, PAPER, True, "e")
        for i, key in enumerate((*PURPOSES, "all")):
            y = 574 + i * 55
            chosen = key == p.purpose
            self.box(
                19, y, 813, 53, "#e0f2ea" if chosen else LIGHT if i % 2 == 0 else PAPER
            )
            if key != "all":
                self.box(19, y, 4, 53, ACCENT[key])
                self.buttons.append((19, y, 832, y + 53, lambda k=key: self.focus(k)))
            self.text(28, y + 26, LABELS[key], 15, INK, True)
            first = original["by_purpose"][key]
            for j, row in enumerate((first, p.frame["by_purpose"][key])):
                color = TEAL if j else MUTED
                yy = y + 13 + j * 25
                self.text(143, yy, "Active" if j else "Original", 13, color, bool(j))
                values = (
                    f"{row['bay']} / {row['gate']}",
                    f"{row['waiting']:.1f}",
                    f"{row['spillback']:.1f}",
                    row["missed"],
                    row["completed"],
                    row["unfinished"],
                    row["unserved"],
                    f"{row['mean']:.1f}" if row["mean"] is not None else "—",
                )
                for x, val in zip(columns, values, strict=True):
                    self.text(x, yy, str(val), 14, color, bool(j) and row != first, "e")
        self.text(
            22,
            809,
            "Wait and Spill count vehicle-ticks stopped, with Spill limited to queues reaching the detector.",
            14,
            MUTED,
        )
        self.text(
            22,
            832,
            "Late counts completed trips past their target. Mean uses finished trips only. Bay / Gate counts route choices.",
            14,
            MUTED,
        )

    def detail(self):
        p = self.p
        self.box(850, 493, 470, 369, NAVY)
        self.text(879, 521, "Follow a request", 18, PAPER, True)
        self.text(
            1290,
            521,
            f"{LABELS[p.purpose]}   ·   #{p.trip['slot']}",
            15,
            MINT,
            True,
            "e",
        )
        point = {s["id"]: s["name"] for s in p.run.sites}
        self.text(
            879,
            561,
            f"{point[p.trip['from_id']]} → {point[p.trip['to_id']]}    ·    {p.trip['kind'].title()}",
            17,
            PAPER,
            True,
        )
        self.button(
            1196, 541, 43, "‹", lambda: self.focus(p.purpose, -1), dark=True, h=32
        )
        self.button(
            1249, 541, 43, "›", lambda: self.focus(p.purpose, 1), dark=True, h=32
        )
        self.text(
            879,
            591,
            f"Leaves {p.trip['arrival']:.2f}    ·    Due {p.trip['due_step'] / STEPS:.2f}    ·    ID {p.trip['request_id'][:8]}",
            14,
            PAPER,
        )
        for i, run in enumerate((self.study.base, p.run)):
            m = run.measurement
            y = 627 + i * 28
            color = PAPER if not i else MINT
            self.text(879, y, "Active" if i else "Original", 15, color, True)
            self.text(971, y, ROADS[m.routes.get(p.identity)], 15, color)
            travel = m.travel.get(p.identity)
            self.text(
                1290,
                y,
                "No route" if travel is None else f"{travel / STEPS:.2f} ticks total",
                15,
                color,
                True,
                "e",
            )
        self.button(878, 685, 191, "Find on bridge", self.find, dark=True)
        self.button(
            1079,
            685,
            211,
            "Find changed route"
            if p.run.case != "base"
            else ("Try moved freight" if p.purpose == "freight" else "Try moved jobs"),
            lambda: self.find(True),
            dark=True,
            active=p.run.case != "base",
        )
        self.box(879, 743, 411, 1, SLATE)
        self.button(
            879,
            761,
            180,
            "Checking…" if self.future else "Verify replay",
            self.check,
            dark=True,
        )
        self.text(1290, 779, "Runs without the map", 14, PAPER, False, "e")
        self.text(
            879,
            823,
            self.message
            if self.checked == p.trace.run_id
            else "Verify finishes this run and compares every turn.",
            14,
            MINT,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    root = tk.Tk()
    DemandWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
