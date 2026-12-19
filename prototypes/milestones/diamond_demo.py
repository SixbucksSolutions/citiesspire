"""Ramp lab. Compare the built-in diamond with a local copy missing its eastbound exit."""

import argparse
import time
import tkinter as tk

from demo_window import Anchor, fit_demo
from diamond_network import MOVEMENTS
from diamond_playback import Playback
from diamond_study import Study, verify
from diamond_view import DiamondView
from path_demo import display_frame
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

W, H = 1320, 874
SLATE = "#244652"
SOFT = "#deebe6"
WASH = "#eef3ee"
AMBER = "#fff0d6"
GOLD = "#ffcb73"
BRICK = "#f8dfd6"
NAMES = {
    "eb_inner": "EB inside",
    "eb_outer": "EB exit lane",
    "eb_main": "Deck E",
    "eb_off": "Exit B",
    "eb_on": "On-ramp E",
    "eb_out": "East",
    "wb_inner": "WB inside",
    "wb_outer": "WB exit lane",
    "wb_main": "Deck W",
    "wb_off": "Exit A",
    "wb_on": "On-ramp W",
    "wb_out": "West",
    "next_exit": "Next exit north",
    "n_in": "North",
    "s_in": "South",
    "n_out": "North",
    "s_out": "South",
    "ab": "A to B",
    "ba": "B to A",
}


def route_text(keys):
    return "  ›  ".join(NAMES[k] for k in keys) if keys else "No legal route"


def time_text(value):
    return "—" if value is None else f"{value:.1f}"


def access_label(before, after):
    if not after:
        return "No route"
    return "Detour" if before != after else "Direct"


class DiamondWindow:
    """All movement and accounting come from the same paired headless study."""

    def __init__(self, root, seed=42, *, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Ramp lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.map = DiamondView(self.view, self.scale)
        self.study = Study(seed)
        self.summary = self.study.report()
        self.groups = {pair: self.study.movement(*pair) for pair in MOVEMENTS}
        self.requests = {r["slot"]: r for r in self.study.base.requests}
        self.p = Playback(self.study, directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.buttons = []
        self.timer = None
        self.proof = None
        self.speed = 2
        self.anchor = 0.0
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        root.bind("<Escape>", lambda _: self.cancel())
        root.protocol("WM_DELETE_WINDOW", self.close)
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

    def button(self, x, y, w, label, fn, *, active=False, dark=False, h=36, bg=None):
        fill, fg = (SLATE, PAPER) if dark else (bg or SOFT, INK)
        if active:
            fill, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, h, fill)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (fn for a, b, c, d, fn in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        if fn := self.target(event):
            fn()

    @property
    def shown(self):
        return self.study.arm if self.p.pending else self.p.arm

    @property
    def pair(self):
        req = self.requests[self.p.slot]
        return (req["origin"], req["destination"])

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop()
        self.p.close()
        self.reader.set()
        self.root.destroy()

    def preview(self):
        self.stop()
        self.p.preview(True)
        self.draw()

    def cancel(self):
        if self.p.pending:
            self.p.preview(False)
            self.draw()

    def select(self, applied):
        self.stop()
        self.p.select(applied)
        self.proof = None
        self.draw()

    def follow(self, slot):
        if self.p.running:
            self.play()
        self.p.follow(slot)
        self.draw()

    def play(self):
        if self.p.pending:
            return
        self.stop()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(30, self.pulse)

    def rate(self, speed):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / speed
        self.speed = speed
        self.draw()

    def pulse(self):
        self.timer = None
        elapsed = (time.perf_counter() - self.anchor) * self.speed
        if elapsed >= 1:
            self.anchor += int(elapsed) / self.speed
            self.p.seek(self.p.tick + int(elapsed), guided=True)
            self.draw()
        else:
            self.draw_map(display_frame(self.p.arm, self.p.tick, elapsed))
        if self.p.running:
            self.timer = self.root.after(30, self.pulse)

    def seek(self, tick):
        if not self.p.pending:
            self.stop()
            self.p.seek(tick)
            self.draw()

    def check(self):
        if self.p.pending:
            return
        if self.p.running:
            self.play()
        self.proof = "Checking both layouts…"
        self.draw()
        self.root.update_idletasks()
        try:
            proof = verify(self.study)
        except OSError, ValueError:
            self.proof = "Replay check failed"
        else:
            self.proof = (
                f"{proof['matched']}/{proof['total']} records matched"
                if proof["passed"]
                else f"Mismatch at tick {proof['matched']}"
            )
            self.p.checked(proof)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        self.draw_map(None if self.p.pending else self.p.current)
        self.movements()
        self.details()
        self.comparison()

    def header(self):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(215, 31, "Ramp lab", 19, MINT)
        if p.pending:
            self.text(361, 32, "Preview only", 17, GOLD, True)
            self.text(
                530,
                32,
                "The stock diamond stays intact. Apply starts a local run at tick 0.",
                16,
                PAPER,
            )
        else:
            state = "Running" if p.running else "Complete" if p.complete else "Paused"
            self.text(348, 31, state, 16, GOLD, True)
            self.text(450, 31, f"Tick {p.tick} / {p.end}", 15, PAPER)
            self.button(
                582,
                14,
                92,
                "Pause" if p.running else "Replay" if p.complete else "Play",
                self.play,
                active=True,
                dark=True,
            )
            for i, s in enumerate((1, 2, 4)):
                self.button(
                    686 + i * 56,
                    14,
                    50,
                    f"{s}×",
                    lambda s=s: self.rate(s),
                    active=self.speed == s,
                    dark=True,
                )
            for x, w, label, t in (
                (877, 82, "Start", 0),
                (967, 88, "At fork", self.study.fork),
                (1063, 124, "Peak queue", self.study.peak),
                (1195, 101, "Final", p.end),
            ):
                self.button(
                    x,
                    14,
                    w,
                    label,
                    lambda t=t: self.seek(t),
                    active=t == p.tick,
                    dark=True,
                )
            self.box(0, 62, W * p.tick / p.end, 2, MINT)
        self.box(0, 64, W, 62, AMBER if p.pending else WASH)
        if p.pending:
            self.text(24, 94, "Local copy   /   v2", 17, INK, True)
            self.text(
                212,
                94,
                "Remove the eastbound exit to B. Inspect the lost route and detour below.",
                15,
                INK,
            )
            self.button(
                966, 77, 153, "Apply edit", lambda: self.select(True), active=True
            )
            self.button(1131, 77, 138, "Cancel", self.cancel)
        else:
            self.button(
                22, 77, 106, "Stock", lambda: self.select(False), active=not p.applied
            )
            if not p.applied:
                self.button(138, 77, 157, "Remove ramp", self.preview)
                self.text(316, 94, "Diamond v1   ·   Four ramps", 16, INK, True)
                hint = "Remove ramp to preview an edit, or Play the original."
            else:
                self.text(
                    151,
                    94,
                    "Local copy v2   ·   Eastbound exit removed",
                    16,
                    RUST,
                    True,
                )
                hint = "Stock restores all four ramps."
            if p.complete:
                hint = "Compare outcomes below. Check replay verifies both layouts."
            elif p.tick == self.study.fork:
                hint = (
                    "At the fork   ·   Compare the two approach lanes. Play continues."
                )
            elif p.tick == self.study.peak:
                hint = "Peak queue in the edit   ·   Play continues to the last exit."
            self.text(1294, 94, hint, 15, MUTED, False, "e")

    def draw_map(self, frame):
        route = self.shown.outcomes[self.p.slot]["planned"]
        self.view.delete("road_map")
        self.map.draw(
            self.shown.design, frame, route, self.p.slot, preview=self.p.pending
        )

    def movements(self):
        self.box(0, 574, 850, 300, PAPER)
        self.text(23, 599, "Where can drivers go?", 20, INK, True)
        self.text(
            824,
            599,
            "Select a movement   ·   Letters mark the four gateways",
            14,
            MUTED,
            False,
            "e",
        )
        which = "arm" if self.p.pending or self.p.applied else "base"
        for i, pair in enumerate(MOVEMENTS):
            col, row = divmod(i, 3)
            x, y = 24 + col * 204, 656 + row * 52
            if not row:
                self.text(
                    x,
                    635,
                    "From "
                    + {"W": "west", "E": "east", "N": "north", "S": "south"}[pair[0]],
                    14,
                    MUTED,
                    True,
                )
            group = self.groups[pair]
            label = access_label(group["base"]["path"], group[which]["path"])
            color, shade = {
                "No route": (RUST, BRICK),
                "Detour": ("#805220", AMBER),
                "Direct": (TEAL, WASH),
            }[label]
            self.box(x, y, 190, 44, shade)
            self.button(
                x,
                y,
                82,
                " → ".join(pair),
                lambda i=i: self.follow(i),
                active=pair == self.pair,
                h=44,
                bg=SOFT,
            )
            self.text(x + 94, y + 21, label, 15, color, True)
        self.text(
            25,
            834,
            "The freeway crosses above the street. Only ramps connect them.",
            15,
            INK,
            True,
        )
        self.text(
            25,
            857,
            "Gold path    ·    Cyan ring follows your driver    ·    Mint moves    ·    Red waits    ·    Lane chosen before entry",
            13,
            MUTED,
        )

    def details(self):
        p = self.p
        req = self.requests[p.slot]
        trial = self.shown
        outcome = trial.outcomes[p.slot]
        route = outcome["planned"]
        stock = self.study.base.outcomes[p.slot]["planned"]
        status = access_label(stock, route)
        self.box(850, 126, 470, 317, WASH)
        self.text(
            874,
            155,
            "Access preview" if p.pending else "Follow a driver",
            20,
            INK,
            True,
        )
        self.text(1294, 155, f"Seed {self.study.seed}", 14, MUTED, True, "e")
        for i, (x, w, label) in enumerate(
            (
                (874, 136, "Follow north"),
                (1019, 138, "Follow south"),
                (1166, 128, "Through"),
            )
        ):
            self.button(
                x, 181, w, label, lambda i=i: self.follow(i), active=i == p.slot
            )
        self.text(
            874,
            248,
            f"{req['kind'].title()} #{p.slot}     {' → '.join(self.pair)}",
            19,
            INK,
            True,
        )
        self.text(
            1294, 248, status, 16, TEAL if status == "Direct" else RUST, True, "e"
        )
        self.text(874, 282, route_text(route), 15, INK, True)
        if not route:
            cue = "The deck crosses the street without a turn."
        elif p.pending:
            cue = (
                "Via the next exit. The stock lane remains intact."
                if status == "Detour"
                else "This path still reaches its destination."
            )
        else:
            v = next((v for v in p.current["vehicles"] if v["slot"] == p.slot), None)
            if v:
                activity = (
                    "Crossing"
                    if v["crossing"]
                    else "Stopped"
                    if v["stopped"]
                    else "Moving"
                )
                cue = f"{activity}   ·   {NAMES[v['link']]}   ·   {trial.network.links[v['link']].capacity} spaces"
            elif p.tick < req["arrival"]:
                cue = f"Requested departure at tick {req['arrival']}"
            elif (
                outcome["travel"] is not None
                and p.tick >= req["arrival"] + outcome["travel"]
            ):
                cue = f"Arrived at tick {req['arrival'] + outcome['travel']}   ·   {outcome['travel']} ticks in total"
            else:
                cue = "Waiting for room to enter"
        self.text(874, 313, cue, 15, MUTED)
        self.box(874, 340, 420, 1, LINE)
        self.text(
            874,
            368,
            "Preview   ·   Final totals"
            if p.pending
            else f"Live traffic   ·   Tick {p.tick}",
            16,
            INK,
            True,
        )
        counts = p.current["counts"]
        mid = ("detours", "Detours") if p.pending else ("queued", "Queued")
        for i, (key, label) in enumerate(
            (
                ("completed", "Arrived"),
                mid,
                ("unfinished", "Unfinished"),
                ("unserved", "No route"),
            )
        ):
            x = 874 + 108 * i
            self.text(
                x,
                396,
                str(counts[key]),
                21,
                RUST if key == "unserved" and counts[key] else TEAL,
                True,
            )
            self.text(x, 423, label, 13, MUTED)

    def comparison(self):
        p = self.p
        group = self.groups[self.pair]
        self.box(850, 443, 470, 431, NAVY)
        self.text(874, 472, "Full run   /   " + " → ".join(self.pair), 18, MINT, True)
        self.text(1166, 472, "Stock", 14, PAPER, True, "e")
        self.text(1294, 472, "Edited", 14, PAPER, True, "e")
        for i, (key, label) in enumerate(
            (
                ("completed", "Arrived / requested"),
                ("unserved", "No route"),
                ("unfinished", "Unfinished"),
                ("peak", "Peak queue"),
                ("stops", "Stops"),
                ("spillback", "Spillback · vehicle-ticks"),
                ("mean", "Mean trip · ticks"),
            )
        ):
            y = 505 + i * 25
            self.text(874, y, label, 14, PAPER)
            for x, name in ((1166, "base"), (1294, "arm")):
                m = group[name]
                value = m[key]
                if key == "completed":
                    value = f"{value} / {m['requested']}"
                elif key == "mean":
                    value = time_text(value)
                self.text(
                    x,
                    y,
                    str(value),
                    15,
                    GOLD if key == "unserved" and value else PAPER,
                    True,
                    "e",
                )
        self.box(874, 680, 420, 1, SLATE)
        self.text(874, 705, "All movements   /   Both layouts", 16, MINT, True)
        edited = self.study.arm.at(self.study.end)["counts"]
        self.text(
            874,
            735,
            f"Edit   ·   {edited['detours']} detours    /    {edited['unserved']} no route    /    {edited['unfinished']} unfinished",
            15,
            PAPER,
        )
        matched = self.summary["matched"]
        delta = matched["net_time"]
        self.text(
            874,
            763,
            f"{matched['count']} matched trips   ·   {abs(delta):,} ticks {'more' if delta > 0 else 'less' if delta < 0 else 'difference'} in total",
            15,
            PAPER,
        )
        self.text(
            874,
            788,
            "Lost trips change congestion and are excluded from time.",
            14,
            GOLD,
        )
        if p.pending:
            self.text(
                874,
                834,
                "Apply edit or Cancel in the bar above the map.",
                16,
                MINT,
                True,
            )
        else:
            self.button(
                874, 815, 158, "Check replay", self.check, active=True, dark=True
            )
            self.text(
                1294,
                833,
                self.proof or "Both layouts   ·   Every tick",
                14,
                PAPER,
                True,
                "e",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    DiamondWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
