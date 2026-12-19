"""Select, preview and test a two-junction U-turn restriction on a divided road."""

import argparse
import time
import tkinter as tk

from demo_window import Anchor, fit_demo
from path_playback import Playback
from path_study import Study, check
from path_view import PathView
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

W, H = 1320, 874
SLATE = "#244652"
WASH = "#eef3ed"
SOFT = "#dfebe5"
GOLD = "#ffca65"
BLUE = "#386a9b"
CHART = (880, 471, 1292, 544)
SIDE = {"n": "north", "s": "south"}


def display_frame(arm, tick, fraction):
    """Follow a link or its turn connector between two committed samples."""
    frame = arm.at(tick)
    if not 0 < fraction < 1 or tick >= arm.end:
        return frame
    following = {v["slot"]: v for v in arm.at(tick + 1)["vehicles"]}
    bodies = []
    for v in frame["vehicles"]:
        nxt = following.get(v["slot"])
        same = nxt and (v["link"], v["crossing"]) == (nxt["link"], nxt["crossing"])
        end = nxt["progress"] if same and nxt else 1
        progress = v["progress"] + (end - v["progress"]) * fraction
        bodies.append(dict(v, progress=progress))
    return dict(frame, vehicles=bodies)


def fmt(value):
    return "—" if value is None else f"{value:.1f}"


class PathWindow:
    """All input changes replay the paired experiment from identical requests."""

    def __init__(self, root, seed=42, *, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Two lefts")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.study = Study(seed)
        self.p = Playback(self.study, directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.map = PathView(self.view, self.scale, self.select_gate)
        self.map.canvas.place(x=0, y=self.px(122))
        self.timer = None
        self.pending = None
        self.proof = None
        self.speed = 2
        self.buttons = []
        self.view.bind("<Button-1>", self.click)
        self.view.bind("<Motion>", self.hover)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        root.bind("<Escape>", lambda _: self.cancel())
        for i, n in enumerate((1, 2, 4), 1):
            root.bind(str(i), lambda _, rate=n: self.rate(rate))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def px(self, x):
        return round(self.scale * x)

    def box(self, x, y, w, h, fill):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline="",
        )

    def text(self, x, y, s, size=15, color=INK, bold=False, anchor: Anchor = "w"):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=s,
            anchor=anchor,
            fill=color,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, w, label, fn, *, active=False, dark=False, h=36):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for left, top, right, bottom, fn in self.buttons:
            if left <= x < right and top <= y < bottom:
                return fn
        a, b, c, d = CHART
        if a <= x <= c and b <= y <= d:
            return lambda: self.seek(round((x - a) / (c - a) * self.study.end))
        return None

    def click(self, event):
        fn = self.target(event)
        if fn:
            fn()

    def hover(self, event):
        self.view.configure(cursor="hand2" if self.target(event) else "")

    def stop_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def pause(self):
        self.stop_timer()
        if self.p.running:
            self.p.toggle()

    def close(self):
        self.stop_timer()
        self.p.finish("window_close")
        self.reader.set()
        self.root.destroy()

    def cancel(self):
        self.pending = None
        self.draw()

    def select_gate(self, key):
        self.pause()
        if key.endswith("_in"):
            self.pending = key
            self.draw()
        elif self.pending and self.pending[0] == key[0]:
            self.change_side(SIDE[key[0]])
        else:
            # Exit first, or the wrong exit: keep the current trial unchanged.
            self.pending = self.pending or "choose"
            self.draw()

    def change_side(self, side):
        self.pending = None
        self.p.movement = "return"
        if side != self.study.side:
            self.replace(Study(self.study.seed, side, self.study.bypass), False)
        else:
            self.draw()

    def follow(self, key):
        self.pause()
        self.pending = None
        self.p.follow(key)
        self.draw()

    def replace(self, study, applied):
        self.stop_timer()
        self.pending = None
        if self.study is not study:
            self.proof = None
        self.study = study
        self.p.start(study, applied)
        self.draw()

    def toggle_bypass(self):
        s = self.study
        self.replace(Study(s.seed, s.side, not s.bypass), self.p.applied)

    def seek(self, tick):
        self.stop_timer()
        self.pending = None
        self.p.seek(tick)
        self.draw()

    def play(self):
        self.stop_timer()
        self.pending = None
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(24, self.pulse)

    def rate(self, n):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / n
        self.speed = n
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
            self.timer = self.root.after(24, self.pulse)

    def verify(self):
        self.pause()
        self.proof = "Checking both plans…"
        self.draw()
        self.root.update_idletasks()
        try:
            count = check(self.study)
            self.proof = f"{count} records matched"
            self.p.record_check(count)
        except (ValueError, OSError) as error:
            self.proof = (
                f"Check failed · {error}"
                if isinstance(error, ValueError)
                else "Evidence write failed"
            )
            self.p.record_check(None)
        self.draw()

    def draw_map(self, frame):
        s = self.study
        selecting = self.pending is not None
        focus = self.p.movement
        returning = focus == "return"
        path = s.direct if returning else s.preview[focus]
        if not path:
            raise RuntimeError("An independent movement lost its route")
        self.map.draw(
            frame,
            () if selecting else path,
            s.alternate if returning and not selecting else (),
            (None if self.pending == "choose" else self.pending)
            if selecting
            else path[0],
            None if selecting else path[-1],
            self.p.applied and returning and not selecting,
            self.p.slot,
            closed_loop=None if s.bypass else s.loop,
        )

    def draw(self):
        self.view.delete("all")
        self.buttons = []
        p, s = self.p, self.study
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.box(23 + i * 10, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(220, 32, "Two lefts", 18, MINT)
        self.text(
            370,
            32,
            "Running" if p.running else "Complete" if p.complete else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(480, 32, f"Tick {p.tick} / {s.end}", 16, PAPER)
        self.button(
            676,
            14,
            104,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play,
            dark=True,
            active=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                793 + 59 * i,
                14,
                52,
                f"{n}×",
                lambda r=n: self.rate(r),
                dark=True,
                active=self.speed == n,
            )
        self.button(987, 14, 95, "Start", lambda: self.seek(0), dark=True)
        self.button(
            1090,
            14,
            95,
            "Next stop",
            lambda: self.seek(next((t for t in p.holds if t > p.tick), s.end)),
            dark=True,
        )
        self.button(
            1193,
            14,
            103,
            "Final",
            lambda: self.seek(s.end),
            dark=True,
            active=p.complete,
        )
        self.box(0, 64, 852, 58, WASH)
        for i, side in enumerate(("south", "north")):
            self.button(
                20 + 160 * i,
                75,
                150,
                side.title() + " U-turn",
                lambda v=side: self.change_side(v),
                active=side == s.side and not self.pending,
            )
        self.text(360, 93, "Jump to", 14, MUTED)
        for i, (label, tick) in enumerate(
            (("Median", p.median_tick or s.replan), ("Peak queue", s.peak))
        ):
            self.button(
                430 + i * 150,
                75,
                140,
                f"{label}  {tick}",
                lambda t=tick: self.seek(t),
                active=tick == p.tick,
            )
        self.text(829, 93, f"Seed {s.seed}", 14, MUTED, False, "e")
        self.draw_map(p.current)
        for x, color, label in (
            (24, "#219b92", "Selected path"),
            (191, "#d29a2c", "Bypass"),
            (316, "#13bfc6", "Tracked trip"),
            (470, "#d34940", "Stopped"),
        ):
            self.box(x, 577, 14, 8, color)
            self.text(x + 21, 581, label, 13, MUTED)
        self.text(829, 581, "Click ENTER, then EXIT", 14, TEAL, True, "e")
        self.box(852, 64, W - 852, H - 64, WASH)
        self.box(852, 64, 1, H - 64, LINE)
        self.editor()
        self.live()
        self.table()
        self.probe()

    def editor(self):
        s, p = self.study, self.p
        self.text(879, 93, "Movement rule", 21, INK, True)
        self.text(
            1292,
            94,
            "SELECTING" if self.pending else "APPLIED" if p.applied else "PREVIEW",
            13,
            TEAL,
            True,
            "e",
        )
        if self.pending:
            side = SIDE.get(self.pending[0], "")
            self.text(
                879,
                135,
                f"Now choose the {side} exit" if side else "Choose an entry first",
                19,
                TEAL,
                True,
            )
            self.text(879, 171, "A U-turn returns to the same side of the avenue.")
            self.text(879, 197, "Choose ENTER at either end, then EXIT beside it.")
            self.text(
                879,
                231,
                "The map is paused. Your current rule is unchanged.",
                14,
                MUTED,
            )
            self.button(879, 265, 412, "Cancel selection", self.cancel, active=True)
            return
        a, b = ("B", "A") if s.side == "south" else ("A", "B")
        name = s.side.title()
        self.text(
            879,
            132,
            f"{name} entry   →   {a}   →   {b}   →   {name} exit",
            18,
            INK,
            True,
        )
        self.text(
            879,
            164,
            "Only the two lefts together are restricted."
            if p.applied
            else "Ban these two lefts together?",
            16,
            TEAL,
            True,
        )
        self.text(
            879, 190, "Either left alone and the opposite U-turn stay legal.", 15, MUTED
        )
        result = s.groups["return"][1]
        verb = "take" if p.applied else "would take"
        msg = (
            f"{result['detours']} trips {verb} the {s.loop.split('_')[0]} bypass."
            if s.bypass
            else f"{result['unserved']} trips {'have' if p.applied else 'would have'} no legal route."
        )
        self.text(879, 225, msg, 16, TEAL if s.bypass else RUST, True)
        self.button(
            879,
            253,
            207,
            "Remove ban" if p.applied else "Apply U-turn ban",
            lambda: self.replace(s, not p.applied),
            active=True,
            h=42,
        )
        self.button(
            1096,
            253,
            196,
            "Close bypass" if s.bypass else "Open bypass",
            self.toggle_bypass,
            h=42,
        )
        self.text(
            879, 316, "Edits restart both plans with identical traffic.", 14, MUTED
        )

    def live(self):
        s, p = self.study, self.p
        c = p.current["counts"]
        self.box(879, 338, 413, 1, LINE)
        self.text(879, 363, "Ban active" if p.applied else "Open turns", 17, INK, True)
        self.text(
            1292,
            363,
            f"{c['offmap']} waiting off map  ·  {c['unserved']} unserved",
            14,
            MUTED,
            False,
            "e",
        )
        for i, (key, label) in enumerate(
            (
                ("completed", "Arrived"),
                ("unfinished", "Unfinished"),
                ("queued", "Stopped"),
                ("detours", "Bypasses"),
            )
        ):
            x = 879 + i * 107
            self.text(x, 395, str(c[key]), 23, TEAL, True)
            self.text(x, 423, label, 13, MUTED)
        self.text(879, 452, "Stopped vehicles", 14, INK, True)
        self.text(1292, 452, "Click chart to seek", 13, MUTED, False, "e")
        left, top, right, bottom = CHART
        peak = max(
            f["counts"]["queued"] for arm in (s.base, s.candidate) for f in arm.frames
        )
        for y in (top, bottom):
            self.box(left, y, right - left, 1, LINE)
        for arm, color in ((s.base, BLUE), (s.candidate, RUST)):
            points = [
                v
                for f in arm.frames
                for v in (
                    self.px(left + (right - left) * f["tick"] / s.end),
                    self.px(
                        bottom - (bottom - top) * f["counts"]["queued"] / max(peak, 1)
                    ),
                )
            ]
            self.view.create_line(*points, fill=color, width=max(1, self.px(1.5)))
        self.box(left + (right - left) * p.tick / s.end, top, 2, bottom - top, NAVY)
        self.text(left, 565, "Open", 14, BLUE, True)
        self.text(left + 62, 565, "Ban", 14, RUST, True)
        self.text(
            right,
            565,
            f"Peak with ban   {s.candidate.at(s.peak)['counts']['queued']}",
            14,
            MUTED,
            False,
            "e",
        )

    def table(self):
        s = self.study
        self.box(20, 603, 810, 1, LINE)
        self.text(23, 626, "Trip times by movement", 18, INK, True)
        self.text(
            829,
            626,
            "Click a row to follow a trip   ·   Full-run mean ticks",
            14,
            MUTED,
            False,
            "e",
        )
        self.box(22, 647, 808, 27, NAVY)
        self.text(34, 660, "Movement  ›", 13, PAPER, True)
        for x, label in (
            (307, "Trips"),
            (423, "Open"),
            (536, "Ban"),
            (644, "Change"),
            (745, "Detours"),
            (819, "No route"),
        ):
            self.text(x, 660, label, 13, PAPER, True, "e")
        south = s.side == "south"
        labels = (
            s.side.title() + " U-turn",
            "First left only",
            "Second left only",
            "North U-turn" if south else "South U-turn",
            "East → west" if south else "West → east",
            "All movements",
        )
        for i, ((key, (base, after)), label) in enumerate(
            zip(s.groups.items(), labels, strict=True)
        ):
            y = 676 + 27 * i
            selected = key == self.p.movement
            if key != "all":
                self.buttons.append((22, y, 830, y + 27, lambda k=key: self.follow(k)))
            if selected or i == 5 or i % 2 == 0:
                self.box(
                    22, y, 808, 26, "#d6f0e7" if selected else SOFT if i == 5 else WASH
                )
            bold = selected or key == "all"
            self.text(
                34,
                y + 13,
                label + ("   ›" if key != "all" else ""),
                14,
                TEAL if selected else INK,
                bold,
            )
            delta = (
                "—"
                if after["completed"] != base["requested"]
                or base["completed"] != base["requested"]
                else f"{after['mean'] - base['mean']:+.1f}"
            )
            for x, value in (
                (307, base["requested"]),
                (423, fmt(base["mean"])),
                (536, fmt(after["mean"])),
                (644, delta),
                (745, after["detours"]),
                (819, after["unserved"]),
            ):
                self.text(
                    x,
                    y + 13,
                    str(value),
                    14,
                    RUST if x == 819 and value else INK,
                    bold,
                    "e",
                )
        self.text(
            24,
            854,
            "No route = no legal path to the destination. Means use completed trips only.",
            13,
            MUTED,
        )

    def probe(self):
        s, p = self.study, self.p
        self.box(853, 594, W - 853, H - 594, NAVY)
        origin, dest = s.movements[p.movement]
        segment = {"s": "South", "n": "North", "e": "East", "w": "West"}
        self.text(
            879,
            621,
            f"Tracked trip  #{p.slot}   ·   {segment[origin[0]]} → {segment[dest[0]]}",
            18,
            PAPER,
            True,
        )
        out = p.arm.outcomes[p.slot]
        tick = out["replan_tick"]
        if out["status"] == "unserved":
            state = "No legal path. This trip never entered."
        elif tick is None:
            state = "This trip has not reached the median."
        elif p.tick < tick:
            state = f"Watch for a new route at tick {tick} in the median."
        elif p.movement != "return":
            state = f"Replanned at tick {tick}. This path stays legal in both runs."
        elif not p.applied:
            state = "Replanned in the median. Both lefts are legal."
        else:
            state = f"Entry remembered at tick {tick}. Take the {s.loop.split('_')[0]} bypass."
        self.text(879, 654, state, 15, MINT, True)
        base = s.base.outcomes[p.slot]
        ban = s.candidate.outcomes[p.slot]
        self.text(879, 683, f"Open   {base['travel']} ticks", 15, PAPER)
        self.text(
            1084,
            683,
            f"Ban   {ban['travel']} ticks"
            if ban["travel"] is not None
            else "Ban   No route",
            15,
            GOLD,
        )
        self.box(879, 704, 413, 1, SLATE)
        self.text(879, 727, "Downstream blockage", 15, PAPER, True)
        self.text(1292, 727, "Full runs", 13, MINT, False, "e")
        a, b = (x.frames[-1]["counts"]["spillback"] for x in (s.base, s.candidate))
        self.text(
            879, 754, f"Open   {a}    ·    Ban   {b}    head-vehicle ticks", 15, PAPER
        )
        self.text(879, 778, "A full exit can hold a driver even at green.", 14, MINT)
        self.button(879, 805, 155, "Check replay", self.verify, dark=True, active=True)
        self.text(
            1292,
            823,
            self.proof or "Both plans  ·  Every turn",
            14,
            GOLD if self.proof else PAPER,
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
    PathWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
