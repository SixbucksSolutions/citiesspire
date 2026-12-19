"""Lane lab. Watch a single driver's choice, then inspect effects on other trips."""

import argparse
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from choice_flow import MODES, STEPS
from choice_playback import Playback
from choice_study import Study, verify
from choice_view import ChoiceView
from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

W, H = 1320, 874
SLATE = "#244652"
SOFT = "#deebe6"
WASH = "#eef3ee"
GOLD = "#ffcb73"
LABELS = {
    "required": "Required only",
    "solo": "Driver 0 only",
    "mixed": "Mixed",
    "all": "All eligible",
}
EXPLAIN = {
    "required": "Drivers change lanes only to merge from the feeder.",
    "solo": "Only driver #0 can switch for a faster lane. Required merges still apply.",
    "mixed": "A seeded group can switch for time. The other drivers only merge.",
    "all": "Every eligible driver may seek a faster lane. Preferences and safety still apply.",
}


def ticks(steps):
    return "—" if steps is None else f"{steps / STEPS:,.2f}"


def effect(steps):
    if steps is None:
        return "Unpaired"
    if steps == 0:
        return "No change"
    return f"{ticks(abs(steps))} {'saved' if steps > 0 else 'lost'}"


def lane_label(body):
    if body is None:
        return "Off road"
    if len(body["lanes"]) > 1:
        return "Both lanes held"
    return {1: "Lane 1", 2: "Lane 2", 3: "Feeder"}[body["lane"]]


def between(current, following, fraction):
    """Smooth presentation only. Compare the committed frames in telemetry."""
    bodies = {v["slot"]: v for v in following["vehicles"]}
    result = []
    for v in current["vehicles"]:
        other = bodies.get(v["slot"])
        if other:
            v = {
                **v,
                **{
                    axis: v[axis] + fraction * (other[axis] - v[axis])
                    for axis in ("x", "y")
                },
            }
        result.append(v)
    return {**current, "vehicles": result}


class ChoiceWindow:
    """Time is shared across four policies. Selection cannot alter a trip."""

    def __init__(self, root, seed=42, *, directory=None, study=None):
        self.root = root
        root.title("CitiesSpire  ·  Lane lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.map = ChoiceView(self.view, self.scale)
        self.buttons = []
        self.timer = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.directory = directory
        self.reader = None
        self.speed = 1
        self.anchor = 0.0
        self.checking = False
        self.status = "All four runs   ·   Every step"
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        if study is None:
            self.box(0, 0, W, H, NAVY)
            self.text(64, 359, "CitiesSpire   /   Lane lab", 34, MINT, True)
            self.text(
                64, 423, "Running the same approach with four lane policies…", 21, PAPER
            )
            self.wait(self.pool.submit(Study, seed), self.ready)
        else:
            self.ready(study)

    def wait(self, future, done):
        if not future.done():
            self.root.after(40, self.wait, future, done)
            return
        try:
            result = future.result()
        except Exception as exc:
            self.status = f"Failed · {type(exc).__name__}"
            self.checking = False
            if self.reader is None:
                self.text(64, 478, self.status, 18, GOLD, True)
            else:
                self.draw()
            raise
        done(result)

    def ready(self, study):
        self.study = study
        self.p = Playback(study, self.directory)
        self.comparisons = {key: study.comparison(key) for key in MODES}
        self.profile = next(
            r["profile"] for r in study.trials["solo"].requests if r["slot"] == 0
        )
        self.reader = start_for_window(self.p.trace, window=self)
        self.root.bind("<space>", lambda _: self.play())
        self.root.bind("<Left>", lambda _: self.seek(self.p.step - 1))
        self.root.bind("<Right>", lambda _: self.seek(self.p.step + 1))
        self.draw()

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

    def text(self, x, y, s, size=15, color=INK, bold=False, anchor: Anchor = "w"):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=s,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, w, label, fn, *, active=False, dark=False):
        fill, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            fill, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, 36, fill)
        self.text(x + w / 2, y + 17, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + 36, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (fn for a, b, c, d, fn in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        if fn := self.target(event):
            fn()

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop()
        if self.reader is not None:
            self.p.close()
            self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def choose(self, mode):
        self.stop()
        self.p.select(mode)
        self.draw()

    def seek(self, step):
        self.stop()
        self.p.seek(max(0, min(step, self.p.end)))
        self.draw()

    def play(self):
        self.stop()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(25, self.pulse)

    def rate(self, speed):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / speed
        self.speed = speed
        self.draw()

    def pulse(self):
        self.timer = None
        elapsed = (time.perf_counter() - self.anchor) * self.speed * STEPS
        if elapsed >= 1:
            self.anchor += int(elapsed) / (self.speed * STEPS)
            self.p.seek(self.p.step + int(elapsed), guided=True)
            self.draw()
        else:
            following = self.study.at(self.p.mode, self.p.step + 1)
            self.draw_map(between(self.p.current, following, elapsed))
        if self.p.running:
            self.timer = self.root.after(25, self.pulse)

    def check(self):
        if self.checking:
            return
        if self.p.running:
            self.play()
        self.checking = True
        self.status = "Replaying four runs…"
        self.draw()
        self.wait(self.pool.submit(verify, self.study), self.checked)

    def checked(self, proof):
        self.checking = False
        self.status = (
            f"{proof['matched']}/{proof['total']} records matched"
            if proof["passed"]
            else f"First difference at {proof['matched']}"
        )
        self.p.checked(proof)
        self.draw()

    def draw_map(self, frame):
        self.view.delete("approach")
        self.map.draw(frame, focus=0)

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        self.draw_map(self.p.current)
        self.live()
        self.table()
        self.details()

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(209, 31, "Lane lab", 19, MINT)
        self.text(
            321,
            31,
            "Running" if p.running else "Complete" if p.complete else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(425, 31, f"Step {p.step} / {p.end}", 15, PAPER)
        self.button(
            566,
            14,
            87,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play,
            active=True,
            dark=True,
        )
        for i, s in enumerate((1, 2, 4)):
            self.button(
                663 + i * 52,
                14,
                46,
                f"{s}×",
                lambda s=s: self.rate(s),
                active=self.speed == s,
                dark=True,
            )
        for x, w, label, t in (
            (836, 66, "Start", 0),
            (910, 97, "Decision", self.study.start),
            (1015, 116, "Mid-change", self.study.middle),
            (1139, 74, "Clear", self.study.finish),
            (1221, 76, "Final", p.end),
        ):
            self.button(
                x, 14, w, label, lambda t=t: self.seek(t), active=t == p.step, dark=True
            )
        self.box(0, 62, W * p.step / p.end, 2, MINT)
        self.box(0, 64, W, 62, WASH)
        for mode, x, w in (
            ("required", 20, 145),
            ("solo", 173, 146),
            ("mixed", 327, 93),
            ("all", 428, 126),
        ):
            self.button(
                x,
                77,
                w,
                LABELS[mode],
                lambda mode=mode: self.choose(mode),
                active=p.mode == mode,
            )
        self.text(580, 94, EXPLAIN[p.mode], 15, INK)
        self.text(1294, 94, f"Seed {self.study.seed}", 14, MUTED, True, "e")

    def live(self):
        p = self.p
        frame = p.current
        body = next((v for v in frame["vehicles"] if v["slot"] == 0), None)
        counts = frame["counts"]
        self.box(0, 433, W, 68, WASH)
        arrival = self.study.trials[p.mode].outcomes[0]
        if body is None:
            cue = (
                "Arrived"
                if arrival["travel"] is not None
                and p.step >= self.departure + arrival["travel"] - 1
                else "Waiting to enter"
            )
        else:
            cue = lane_label(body)
        self.text(23, 451, "Driver #0", 14, MUTED, True)
        self.text(23, 477, cue, 18, TEAL, True)
        self.text(214, 451, "Speed · units/tick", 14, MUTED, True)
        self.text(
            214, 477, f"{body['speed'] * STEPS:.1f}" if body else "—", 18, INK, True
        )
        self.text(415, 451, "Optional moves", 14, MUTED, True)
        self.text(415, 477, str(counts["optional"]), 18, INK, True)
        for x, label, key in (
            (617, "Braking", "braking"),
            (786, "Queued", "queued"),
            (926, "Off map", "offmap"),
            (1070, "Arrived", "completed"),
            (1188, "Unfinished", "unfinished"),
        ):
            self.text(x, 451, label, 14, MUTED, True)
            self.text(x, 477, str(counts[key]), 18, INK, True)

    @property
    def departure(self):
        return next(
            r["arrival"] for r in self.study.trials["solo"].requests if r["slot"] == 0
        )

    def table(self):
        self.text(23, 531, "Did changing lanes save time?", 21, INK, True)
        self.text(
            842, 531, f"Full runs    /    {STEPS} steps per tick", 15, MUTED, False, "e"
        )
        self.box(23, 555, 818, 31, NAVY)
        for x, label in (
            (36, "Policy"),
            (202, "Moves"),
            (288, "Brakes"),
            (380, "Peak Q"),
            (462, "Wait"),
            (555, "Done"),
            (629, "Left"),
            (713, "Net ticks saved"),
        ):
            self.text(x, 570, label, 13, PAPER, True)
        for i, key in enumerate(MODES):
            trial = self.study.trials[key]
            stats = trial.at(trial.end)["counts"]
            y = 586 + i * 39
            active = self.p.mode == key
            if active or not i % 2:
                self.box(23, y, 818, 39, SOFT if active else WASH)
            if active:
                self.box(23, y, 4, 39, TEAL)
            self.text(36, y + 19, LABELS[key], 15, TEAL if active else INK, True)
            for x, k in (
                (203, "optional"),
                (289, "braking"),
                (381, "peak"),
                (462, "waiting"),
                (555, "completed"),
                (629, "unfinished"),
            ):
                self.text(
                    x,
                    y + 19,
                    ticks(stats[k]) if k == "waiting" else str(stats[k]),
                    15,
                    INK,
                    active,
                )
            saved = self.comparisons[key]["net_saved"]
            self.text(
                816,
                y + 19,
                "Base" if key == "required" else f"{saved / STEPS:+.2f}",
                16,
                RUST if saved < 0 else TEAL,
                True,
                "e",
            )
        self.text(
            24,
            767,
            "Moves are optional changes. Brakes count episodes. Wait includes off-map waiting in vehicle-ticks.",
            14,
            MUTED,
        )
        self.text(
            24,
            791,
            "Net savings compare completed pairs with Required only. Positive values mean faster trips.",
            14,
            MUTED,
        )
        self.box(23, 810, 817, 1, LINE)
        self.text(
            24,
            839,
            "Decision, Mid-change and Clear mark driver #0’s first optional maneuver in Driver 0 only.",
            15,
            TEAL,
            True,
        )

    def details(self):
        key = self.p.mode
        stats = self.comparisons[key]
        base = self.study.trials["required"].outcomes[0]
        trial = self.study.trials[key]
        current = trial.outcomes[0]
        self.box(862, 501, 458, 373, NAVY)
        self.text(884, 532, "Driver #0    /    " + LABELS[key], 19, MINT, True)
        self.text(
            884,
            567,
            f"Trip time    {ticks(base['travel'])}  →  {ticks(current['travel'])} ticks",
            16,
            PAPER,
            True,
        )
        self.text(
            884,
            596,
            f"Patience {self.profile['patience']} steps   ·   Minimum gain {self.profile['threshold']} steps",
            14,
            PAPER,
        )
        self.text(
            884,
            618,
            f"Cooldown {self.profile['cooldown']} steps   ·   Same driver in every run",
            14,
            PAPER,
        )
        self.box(884, 637, 411, 1, SLATE)
        for i, (name, field) in enumerate(
            (
                ("Driver #0", "focus_saved"),
                ("Other drivers", "others_saved"),
                ("All matched trips", "net_saved"),
            )
        ):
            y = 658 + 28 * i
            n = stats[field]
            self.text(884, y, name, 15, PAPER, i == 2)
            self.text(
                1295,
                y,
                effect(n),
                16,
                GOLD if n is not None and n < 0 else MINT,
                True,
                "e",
            )
        self.text(
            884,
            749,
            f"{stats['paired']} paired   ·   {stats['gainers']} faster   ·   {stats['losers']} slower   ·   Ticks",
            14,
            PAPER,
            True,
        )
        slot = stats["loss_slot"]
        note = "No matched driver lost time."
        if slot is not None:
            note = f"Largest delay   ·   Driver #{slot} lost {ticks(stats['largest_loss'])} ticks"
        self.text(884, 783, note, 14, GOLD)
        self.button(
            884,
            815,
            148,
            "Check replay",
            self.check,
            active=not self.checking,
            dark=True,
        )
        self.text(1295, 833, self.status, 14, PAPER, True, "e")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    ChoiceWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
