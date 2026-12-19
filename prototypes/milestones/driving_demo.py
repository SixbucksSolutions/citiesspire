"""Paired vehicle paths, reservations and measurements for CitiesSpire."""

import argparse
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from demo_window import Anchor, fit_demo
from driving_playback import Playback
from driving_study import CASES, compare
from driving_view import HEIGHT, WIDTH, Pane
from motion_cases import HORIZONS
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

W, H = 1280, 820
SLATE = "#21404c"
GOLD = "#ffbe52"

# Versioned primary links and credits live beside the comparison write-up:
# ../../docs/comparison-sumo.md, comparison-ots.md and comparison-smarts.md.
NOTES = {
    "merge": (
        "Zipper junctions use symmetric merge rules.",
        "LMRS separates cooperation and gap acceptance.",
        "MOBIL weighs safety and incentives. Alternation from rest is untested.",
    ),
    "brake": (
        "SL2015 models occupied stripes and configurable lateral speed.",
        "Motion plans combine a path with acceleration over time.",
        "The lane list switches in one operation. No dual-lane phase in that transfer.",
    ),
    "exit": (
        "The keep-clear check depends on settings and internal junction lanes.",
        "Conflict behavior can account for stopped traffic downstream.",
        "A downstream check depends on braking distance and the leader's rear.",
    ),
    "turn": (
        "Lane connections define the available turns.",
        "Lane endpoints and permitted changes constrain possible routes.",
        "Transfers preserve lane index where possible, then clamp to available lanes.",
    ),
}

GUIDES = {
    "grant": "At rest, the first driver moves sideways on the left. On the right both lanes are reserved while the car stays still.",
    "both": "The right-hand car now straddles both lanes. Its reservation began before its body crossed the divider.",
    "stopped": "Both speed budgets are zero. The left car still moves sideways. Step back twice to inspect the start of the stop.",
    "resume": "The cars are moving again. The distance rule continues the unfinished lane change from the stopped position.",
    "full": "The bridge exit is full on the right. Other movements can still use the junction. Compare the queues.",
    "pocket": "Each bridge exit lane gained room for one vehicle at tick 18. Full capacity returns at tick 23.",
    "miss": "Car #3 missed I-280 on the left. On the right the same driver can turn directly from lane 1.",
    "turn": "Follow car #3 in yellow. Only the right-hand layout permits its requested turn from this lane.",
}


def metric(value):
    if value is None:
        return "—"
    if isinstance(value, int):
        return str(value)
    return f"{value:.2f}"


class DrivingLab:
    def __init__(self, root, seed=42, case="merge"):
        self.root = root
        self.seed = seed
        self.scale = fit_demo(root, W, H)
        root.title("CitiesSpire  ·  Driving lab")
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.scenes = []
        for x in (26, 652):
            canvas = tk.Canvas(
                self.view,
                width=self.px(WIDTH),
                height=self.px(HEIGHT),
                highlightthickness=0,
            )
            canvas.place(x=self.px(x), y=self.px(178))
            self.scenes.append(canvas)
            canvas.bind("<Button-1>", self.follow)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.timer = None
        self.future = None
        self.cache = {}
        self.player = None
        self.notes = False
        self.speed = 1
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Left>", lambda _: self.nudge(-1))
        root.bind("<Right>", lambda _: self.nudge(1))
        root.bind("<Return>", lambda _: self.next_stop())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.select(case)

    def px(self, n):
        return round(n * self.scale)

    def box(self, x, y, w, h, color):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=color,
            outline="",
        )

    def label(
        self,
        x,
        y,
        value,
        size=15,
        fg=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            anchor=anchor,
            text=value,
            fill=fg,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, width, label, fn, active=False, dark=False):
        color, fg = (SLATE, PAPER) if dark else ("#e6eeea", INK)
        if active:
            color, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, width, 36, color)
        self.label(x + width / 2, y + 17, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + width, y + 36, fn))

    def click(self, event):
        if self.future:
            return
        assert self.player is not None
        x, y = event.x / self.scale, event.y / self.scale
        if 26 <= x <= 1254 and 494 <= y <= 521:
            self.seek(round((x - 26) * self.player.comparison.steps / 1228))
            return
        for a, b, c, d, fn in self.buttons:
            if a <= x < c and b <= y < d:
                fn()
                return

    def stop_timer(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None

    def follow(self, event):
        if self.future:
            return
        assert self.player is not None
        pane = self.panes[self.scenes.index(event.widget)]
        slot = pane.pick(self.player.step, event.x, event.y)
        if slot is not None:
            self.player.follow(slot)
            self.draw()

    def close(self):
        self.stop_timer()
        if self.player:
            self.player.finish("window_close")
            self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.buttons = []
        self.root.destroy()

    def select(self, key):
        if self.future:
            return
        self.stop_timer()
        if self.player:
            self.player.finish("restart")
        self.case = key
        if key in self.cache:
            self.ready()
            return
        self.view.delete("all")
        for canvas in self.scenes:
            canvas.place_forget()
        self.box(0, 0, W, H, NAVY)
        self.label(
            W / 2, 380, "CitiesSpire   /   Driving lab", 26, MINT, True, "center"
        )
        self.label(
            W / 2,
            430,
            "Replaying both variants three times…",
            18,
            PAPER,
            False,
            "center",
        )
        self.future = self.pool.submit(compare, key, self.seed)
        self.timer = self.root.after(25, self.poll)

    def poll(self):
        assert self.future is not None
        self.timer = None
        if not self.future.done():
            self.timer = self.root.after(30, self.poll)
            return
        self.cache[self.case] = self.future.result()
        self.future = None
        self.ready()

    def ready(self):
        pair = self.cache[self.case]
        session = self.player.session if self.player else None
        self.player = Playback(pair, session)
        if not session:
            self.reader = start_for_window(self.player.trace, window=self)
        self.panes = []
        for i, canvas in enumerate(self.scenes):
            canvas.place(x=self.px((26, 652)[i]), y=self.px(178))
            self.panes.append(Pane(canvas, self.scale, pair, i))
        self.draw()

    def schedule(self):
        assert self.player is not None
        self.stop_timer()
        if self.player.running:
            delay = 105 if self.case in HORIZONS else 42
            self.timer = self.root.after(round(delay / self.speed), self.pulse)

    def pulse(self):
        assert self.player is not None
        self.timer = None
        self.player.advance(1)
        self.draw()
        self.schedule()

    def toggle(self):
        if not self.future:
            assert self.player is not None
            self.player.toggle()
            self.draw()
            self.schedule()

    def set_speed(self, speed):
        self.speed = speed
        self.draw()
        self.schedule()

    def seek(self, step):
        assert self.player is not None
        self.player.seek(step)
        self.draw()
        self.schedule()

    def nudge(self, n):
        if not self.future:
            assert self.player is not None
            self.seek(self.player.step + n)

    def next_stop(self):
        if self.future:
            return
        assert self.player is not None
        if self.player.complete:
            return
        self.player.running = False
        self.player.advance(self.player.comparison.steps)
        self.draw()
        self.schedule()

    def restart(self):
        assert self.player is not None
        self.player.restart()
        self.draw()
        self.schedule()

    def toggle_notes(self):
        self.notes = not self.notes
        self.draw()

    def hint(self):
        assert self.player is not None
        p = self.player
        if p.focus != p.comparison.focus:
            return f"Following vehicle #{p.focus} in both views. Click another vehicle or restart to restore the original selection."
        if p.step in p.holds:
            return GUIDES[p.holds[p.step]]
        if p.complete:
            return {
                "merge": "All four drivers cleared. The quarter-step rule spent lateral distance even when the forward speed was zero.",
                "brake": "Both cars recovered. The distance rule froze during the stop. Keep this rule for future merges.",
                "exit": "Both runs requested the same trips. Compare waiting and spillback after the obstruction cleared.",
                "turn": "The extra turn connection let car #3 reach I-280 without switching lanes inside the box.",
            }[self.case]
        return {
            "merge": "The same four drivers wait for alternating releases. Watch the first car in yellow at the moment it gets permission.",
            "brake": "A car brakes during a lane change. Both variants have the same speed budget. Watch the yellow trail as the car stops.",
            "exit": "The same 28 trips approach the junction. The right side has a temporary obstruction at the bridge exit.",
            "turn": "Car #3 receives late advice in both runs. Only the right side permits the turn to I-280 from lane 1.",
        }[self.case]

    def draw(self):
        assert self.player is not None
        p = self.player
        c = p.comparison
        self.view.delete("all")
        self.buttons = []
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(26 + 10 * i, 49 - h, 7, h, MINT)
        self.label(68, 32, "CitiesSpire", 23, PAPER, True)
        self.label(219, 32, "Driving lab", 18, PAPER)
        self.label(
            362,
            32,
            "Complete" if p.complete else "Playing" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.label(470, 32, f"Step {p.step} / {c.steps}", 16, PAPER)
        self.button(
            652,
            14,
            108,
            "Replay" if p.complete else "Pause" if p.running else "Play",
            self.toggle,
            True,
            True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                771 + 49 * i,
                14,
                44,
                f"{n}×",
                lambda n=n: self.set_speed(n),
                self.speed == n,
                True,
            )
        self.button(932, 14, 114, "Next stop", self.next_stop, dark=True)
        self.button(1055, 14, 92, "Finish", lambda: self.seek(c.steps), dark=True)
        self.button(1156, 14, 98, "Restart", self.restart, dark=True)
        for i, (key, spec) in enumerate(CASES.items()):
            self.button(
                26 + 172 * i,
                81,
                164,
                spec[0],
                lambda k=key: self.select(k),
                key == self.case,
            )
        self.label(
            763,
            98,
            f"Seed {self.seed}    ·    {len(c.demand)} vehicles"
            if len(c.demand) > 1
            else f"Seed {self.seed}    ·    1 vehicle",
            15,
            MUTED,
        )
        self.button(
            1063,
            81,
            191,
            "Show measurements" if self.notes else "Other engines",
            self.toggle_notes,
            self.notes,
        )
        for i, pane in enumerate(self.panes):
            arm = pane.replay
            f = arm.frames[p.step]
            target = pane.paint(p.step, p.focus)
            x = (26, 652)[i]
            self.label(x, 150, arm.label, 23, INK, True)
            self.label(
                x + WIDTH,
                151,
                "A   /   Baseline" if i == 0 else "B   /   Alternative",
                14,
                MUTED,
                True,
                "e",
            )
            self.box(x, 426, WIDTH, 47, "#e7eeea")
            if self.case in HORIZONS:
                detail = (
                    f"#{p.focus}    Step travel   {metric(target['travel'])}     Budget   {metric(target['speed'])}"
                    if target
                    else f"#{p.focus}    Off map"
                )
            else:
                detail = f"Arrived   {f['successful']}     Waiting   {f['waiting']:.1f}     Missed   {f['missed']}"
            self.label(x + 13, 449, detail, 15, INK, True)
            self.label(
                x + WIDTH - 13, 449, f"Queued   {f['queued']}", 15, TEAL, True, "e"
            )
        self.box(26, 505, 1228, 5, LINE)
        self.box(26, 505, 1228 * p.step / c.steps, 5, TEAL)
        for step in p.holds:
            self.box(26 + 1228 * step / c.steps - 2, 499, 4, 17, GOLD)
        self.box(26 + 1228 * p.step / c.steps - 4, 496, 8, 22, NAVY)
        self.label(26, 545, self.hint(), 17, INK, True)
        self.box(26, 574, 1228, 1, LINE)
        if self.notes:
            self.draw_notes()
        else:
            self.draw_numbers()
        self.box(0, 775, W, 45, NAVY)
        self.label(
            26,
            797,
            "Click a vehicle to follow it.    Click the timeline to seek.    ←  →   Step      Space   Play or pause",
            14,
            PAPER,
        )
        self.label(
            1254, 797, "Measured in CitiesSpire   ·   Map units", 14, MINT, True, "e"
        )

    def draw_numbers(self):
        assert self.player is not None
        pair = self.player.comparison
        columns = [
            (305, "Min gap", "min_gap"),
            (451, "Max step", "max_step"),
            (573, "Peak queue", "peak"),
        ]
        if self.case in HORIZONS:
            columns.extend(
                (
                    (738, "Stopped slide", "stopped_slide"),
                    (886, "Over budget", "over_budget"),
                )
            )
        else:
            columns.extend(
                ((738, "Spillback", "spillback"), (886, "Missed turns", "missed"))
            )
        self.label(26, 604, "Through this step", 16, INK, True)
        for x, title, _ in columns:
            self.label(x, 604, title, 15, MUTED, True, "e")
        self.label(1053, 604, "Full run (ms)", 15, MUTED, True, "e")
        self.label(1250, 604, "Replay check", 15, MUTED, True, "e")
        for i, arm in enumerate((pair.left, pair.right)):
            f = arm.frames[self.player.step]
            y = 645 + 43 * i
            self.label(26, y, arm.label, 16, INK, True)
            for x, _, field in columns:
                self.label(
                    x,
                    y,
                    metric(f[field]),
                    18,
                    RUST
                    if field in ("stopped_slide", "over_budget", "missed") and f[field]
                    else TEAL,
                    True,
                    "e",
                )
            self.label(1053, y, f"{arm.summary()['median_ms']:.3f}", 16, INK, True, "e")
            match = (
                "3 runs match" if arm.mismatch is None else f"Diff at {arm.mismatch}"
            )
            self.label(
                1250, y, match, 16, TEAL if arm.mismatch is None else RUST, True, "e"
            )
        self.box(26, 713, 1228, 1, LINE)
        self.label(
            26,
            734,
            "Gap uses shared lanes. A dash means no pair yet. Stopped slide sums lateral movement at zero speed."
            if self.case in HORIZONS
            else "Gap uses shared approaches and exits. Spillback counts ticks when a stopped queue reaches an upstream detector.",
            14,
            MUTED,
        )
        self.label(
            26,
            756,
            "Run time is the median of three full simulations per variant. Compare only within this case. Timing is excluded from replay checks.",
            14,
            MUTED,
        )

    def draw_notes(self):
        self.label(
            26,
            604,
            "Reference models   /   Documentation and source review only",
            17,
            INK,
            True,
        )
        for i, title in enumerate(
            ("SUMO 1.24.0", "OpenTrafficSim 1.8.1", "SMARTS V1.0")
        ):
            y = 642 + i * 38
            self.label(26, y, title, 16, TEAL, True)
            self.label(270, y, NOTES[self.case][i], 16, INK)
        self.label(
            26,
            755,
            "No external engines were benchmarked. See docs/driving-comparison.md for primary links, settings and limitations.",
            14,
            MUTED,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--case", choices=CASES, default="merge")
    args = parser.parse_args()
    root = tk.Tk()
    DrivingLab(root, args.seed, args.case)
    root.mainloop()


if __name__ == "__main__":
    main()
