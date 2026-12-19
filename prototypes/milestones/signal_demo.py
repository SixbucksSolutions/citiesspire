"""Explore a pair of coordinated signals, with matching traffic for every edit."""

import argparse
import tkinter as tk
from dataclasses import replace
from itertools import groupby

from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from signal_map import SignalMap
from signal_playback import SignalPlayback, at_b, find_vehicle
from signal_study import (
    ARMS,
    CYCLE,
    HORIZON,
    NAMES,
    STEPS,
    TICKS,
    Timing,
    approach_rows,
    totals,
)

W, H = 1336, 854
BG = "#f1f4ef"
SLATE = "#244652"
BLUE = "#366590"
GOLD = "#ffcb70"
SOFT = "#e1ebe6"
PHASES = (TEAL, BLUE, "#785b39")


def fmt(value):
    return str(value) if isinstance(value, int) else f"{value:.1f}"


class SignalWindow:
    def __init__(self, root, seed=42):
        self.root = root
        root.title("CitiesSpire  ·  Signal coordination")
        root.resizable(False, False)
        self.scale = fit_demo(root, W, H, margin=(36, 98))
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.map = SignalMap(self.view, self.scale)
        self.map.canvas.place(x=0, y=self.px(64))
        self.speed = 2
        self.timer = None
        self.player = SignalPlayback(seed)
        self.reader = start_for_window(self.player.trace, window=self)
        self.show_final = True
        self.dragging = False
        self.view.bind("<Button-1>", self.click)
        self.view.bind("<B1-Motion>", self.drag)
        self.view.bind("<ButtonRelease-1>", self.release)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.nudge(-1))
        root.bind("<Right>", lambda _: self.nudge(1))
        root.bind("<Return>", lambda _: self.apply())
        root.bind("<Escape>", lambda _: self.cancel())
        for key, n in enumerate((1, 2, 4), 1):
            root.bind(str(key), lambda _, rate=n: self.rate(rate))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def px(self, x):
        return round(x * self.scale)

    def rect(self, x, y, w, h, color):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=color,
            outline="",
        )

    def text(
        self,
        x,
        y,
        value,
        size=15,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=value,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            anchor=anchor,
            fill=color,
        )

    def button(
        self, x, y, w, title, action, *, dark=False, selected=False, enabled=True, h=35
    ):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if selected:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        if not enabled:
            bg, fg = (SLATE, "#a4b5bb") if dark else ("#e2e8e3", "#718487")
        else:
            self.buttons.append((x, y, x + w, y + h, action))
        self.rect(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, title, 15, fg, True, "center")

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        if 60 <= x < 876 and 480 <= y < 553:
            self.dragging = True
            self.drag(event)
        elif 930 <= x <= 1305 and 482 <= y <= 510 and not self.player.dirty:
            self.seek(round((x - 930) / 375 * HORIZON))
        else:
            for a, b, c, d, action in self.buttons:
                if a <= x < c and b <= y < d:
                    action()
                    return

    def drag(self, event):
        if self.dragging:
            self.stop_timer()
            self.player.scrub(
                min(CYCLE - 1, max(0, int((event.x / self.scale - 60) // 34)))
            )
            self.draw()

    def release(self, event):
        self.dragging = False

    def stop_timer(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop_timer()
        self.player.finish("window_close")
        self.reader.set()
        self.root.destroy()

    def play(self):
        self.stop_timer()
        self.player.toggle()
        self.draw()
        self.schedule()

    def schedule(self):
        if self.player.running:
            self.timer = self.root.after(round(1000 / (STEPS * self.speed)), self.pulse)

    def pulse(self):
        self.timer = None
        p = self.player
        if p.running:
            p.seek(p.step + 1, guided=True)
            self.draw()
            self.schedule()

    def rate(self, n):
        self.speed = n
        self.draw()

    def seek(self, step):
        if self.player.dirty:
            return
        self.stop_timer()
        self.player.seek(step)
        self.draw()

    def nudge(self, n):
        p = self.player
        if p.preview is not None:
            p.scrub(p.preview + n)
            self.draw()
        else:
            self.seek(p.step + n)

    def stage(self, timing):
        self.stop_timer()
        self.player.stage(timing)
        self.draw()

    def cancel(self):
        self.player.discard()
        self.draw()

    def apply(self):
        p = self.player
        if p.draft.conflict() or not p.dirty:
            return
        self.stop_timer()
        p.apply()
        self.play()

    def restart(self):
        self.stop_timer()
        self.player.start(self.player.run)
        self.draw()

    def follow(self):
        p = self.player
        p.focus = (p.focus + 1) % len(p.group)
        self.draw()

    def table_mode(self):
        self.show_final = not self.show_final
        self.draw()

    def draw(self):
        p = self.player
        self.view.delete("all")
        self.buttons = []
        self.rect(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.rect(24 + i * 10, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(221, 32, "Signal coordination", 18, MINT)
        mode = (
            "Preview"
            if p.preview is not None
            else "Running"
            if p.running
            else "Complete"
            if p.complete
            else "Paused"
        )
        self.text(455, 32, mode, 16, GOLD if not p.running else MINT, True)
        self.text(567, 32, f"Tick {p.tick} / {TICKS}", 16, PAPER)
        self.button(
            720,
            14,
            116,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play,
            dark=True,
            selected=True,
            enabled=not p.dirty,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                849 + i * 63,
                14,
                56,
                f"{n}×",
                lambda rate=n: self.rate(rate),
                dark=True,
                selected=n == self.speed,
            )
        self.button(
            1055, 14, 115, "Restart", self.restart, dark=True, enabled=not p.dirty
        )
        self.button(
            1180,
            14,
            130,
            "See results",
            lambda: self.seek(HORIZON),
            dark=True,
            enabled=not p.dirty,
        )
        if p.preview is None:
            frame = p.sample
            self.map.draw(
                frame["junctions"], frame["greens"], frame["link"], p.selected["id"]
            )
        else:
            self.map.draw([{}, {}], [p.draft.greens(j, p.preview) for j in (0, 1)], [])
        self.timeline()
        self.rect(900, 64, 436, H - 64, BG)
        self.rect(900, 64, 1, H - 64, LINE)
        self.editor()
        self.trip()
        self.results()

    def timeline(self):
        p = self.player
        self.rect(0, 436, 900, 147, NAVY)
        tick = p.preview if p.preview is not None else p.tick % CYCLE
        self.text(24, 458, "Green by approach", 17, PAPER, True)
        self.text(240, 458, f"Tick {tick} in a 24-tick cycle", 14, MINT, True)
        self.text(
            875,
            458,
            "Drag to preview   ·   Blank = all red   ·   Esc returns to traffic",
            14,
            PAPER,
            False,
            "e",
        )
        for j, y in enumerate((482, 520)):
            self.text(25, y + 15, "AB"[j], 17, PAPER, True)
            self.rect(60, y, 816, 30, SLATE)
            ticks = range(CYCLE)
            for states, run in groupby(ticks, key=lambda t: p.draft.greens(j, t)):
                cells = list(run)
                if not states:
                    continue
                x = 60 + 34 * cells[0]
                w = 34 * len(cells)
                if len(states) > 1:
                    color, label = RUST, "!"
                else:
                    i = ARMS[j].index(states[0])
                    color = PHASES[i]
                    label = NAMES[j][i]
                self.rect(x, y, w - 1, 30, color)
                self.text(
                    x + w / 2,
                    y + 14,
                    label if w >= 68 else label[0],
                    14,
                    PAPER,
                    True,
                    "center",
                )
        for t in range(0, CYCLE + 1, 3):
            self.text(60 + 34 * t, 566, str(t), 12, "#bfcece", False, "center")
        self.rect(60 + tick * 34, 478, 2, 76, GOLD)
        self.rect(60 + tick * 34, 478, 34, 3, GOLD)
        self.rect(60 + tick * 34, 552, 34, 2, GOLD)
        self.rect(92 + tick * 34, 478, 2, 76, GOLD)

    def editor(self):
        p = self.player
        d = p.draft
        err = d.conflict()
        self.text(930, 100, "Coordinate light B", 23, INK, True)
        self.text(
            1306,
            100,
            "Preview"
            if p.preview is not None
            else "Applied"
            if p.run.timing != Timing()
            else "Automatic",
            14,
            TEAL,
            True,
            "e",
        )
        self.text(930, 137, "Offset shifts all three greens at B.", 15, MUTED)
        self.text(930, 160, "Light A keeps its automatic cycle.", 15, MUTED)
        for row, (name, value) in enumerate(
            (("B starts later", d.offset), ("Link stays green", d.duration))
        ):
            y = 183 + row * 48
            self.text(930, y + 16, name, 16, INK, True)
            self.text(1205, y + 16, f"{value} ticks", 16, INK, True, "center")
            for shift, x in ((-1, 1107), (1, 1265)):
                new = value + shift
                allowed = not row or 5 <= new <= 12
                self.button(
                    x,
                    y,
                    40,
                    "−" if shift < 0 else "+",
                    lambda v=new, i=row: self.stage(
                        replace(d, duration=v) if i else replace(d, offset=v % CYCLE)
                    ),
                    enabled=allowed,
                )
        self.button(930, 287, 185, "Catch first car", lambda: self.stage(p.align))
        self.button(1125, 287, 180, "Automatic", lambda: self.stage(Timing()))
        if err:
            message = err[1]
            note = f"Blocked at cycle tick {err[0]}. Shorten Link green."
        elif p.preview is not None:
            message = "Preview only. Vehicles are hidden."
            note = (
                f"Apply to restart with the same {p.sample['requested']} trips."
                if p.dirty
                else "Return to continue the current run."
            )
        elif p.step == p.handoff and not p.running:
            message = "The lead car is between lights."
            note = "Press Play to follow it to B."
        elif p.step == p.arrival and not p.running:
            message = "The lead car has reached light B."
            note = "Check the link signal, then press Play."
        elif p.run.timing != Timing():
            message = "Compare the link with the side streets."
            note = "Automatic restores the original cycle."
        else:
            message = "Try Catch first car, then Apply & replay."
            note = "Check what happens to the other approaches."
        self.text(930, 349, message, 15, RUST if err else TEAL, True)
        self.text(930, 371, note, 14, MUTED)
        self.button(
            930,
            393,
            223,
            "Apply & replay",
            self.apply,
            selected=True,
            enabled=p.dirty and not err,
        )
        self.button(
            1163,
            393,
            142,
            "Discard" if p.dirty else "Return",
            self.cancel,
            enabled=p.preview is not None,
        )
        self.rect(920, 445, 396, 1, LINE)

    def trip(self):
        p = self.player
        self.text(930, 469, "Traffic replay", 17, INK, True)
        self.text(
            1305,
            469,
            f"Tick {p.tick}   ·   Step {p.step % STEPS} / 11",
            14,
            MUTED,
            False,
            "e",
        )
        self.rect(930, 491, 375, 7, LINE)
        self.rect(930, 491, 375 * p.step / HORIZON, 7, TEAL)
        self.rect(927 + 375 * p.step / HORIZON, 487, 6, 15, TEAL)
        for x, w, label, step in (
            (930, 106, "Start", 0),
            (1045, 122, "Handoff", p.handoff),
            (1176, 129, "At light B", p.arrival),
        ):
            self.button(
                x, 519, w, label, lambda n=step: self.seek(n), enabled=not p.dirty
            )
        self.text(
            930,
            589,
            f"Follow {p.selected['kind']} #{p.selected['slot']}",
            18,
            INK,
            True,
        )
        self.button(
            1163, 571, 142, "Next vehicle", self.follow, enabled=p.preview is None
        )
        identity = p.selected["id"]
        if p.preview is not None:
            status = "Timing preview   ·   Traffic paused"
        elif any(v["id"] == identity for v in p.sample["link"]):
            status = "Leaving A   ·   Next stop is the link to B"
        else:
            status = "Trip complete"
            for j in range(2):
                if v := find_vehicle(p.sample, j, identity):
                    location = (
                        "In junction"
                        if v["reserved"]
                        else "Stopped"
                        if not v["speed"]
                        else "Moving"
                    )
                    status = f"{location}   ·   Light {'AB'[j]}   ·   Lane {v['lane']}"
                    break
        self.text(930, 624, status, 15, TEAL, True)
        self.text(
            930,
            649,
            f"Wait at B so far   ·   Auto {at_b(p.base, identity, p.step):.2f} → {at_b(p.run, identity, p.step):.2f} ticks",
            15,
            MUTED,
        )

    def results(self):
        p = self.player
        index = HORIZON if self.show_final else p.step
        original = p.base.frames[index]
        actual = p.run.frames[index]
        self.text(24, 608, "Approach results", 18, INK, True)
        self.text(
            218,
            608,
            f"Automatic → applied   ·   Tick {index // STEPS}   ·   A and B count their own exits",
            14,
            MUTED,
        )
        self.button(
            729,
            593,
            146,
            "Show live" if self.show_final else "Show final",
            self.table_mode,
            h=30,
        )
        keys = ("queued", "stops", "waiting", "spillback", "completed", "unfinished")
        columns = (202, 302, 468, 626, 736, 868)
        self.text(25, 641, "Approach", 14, MUTED, True)
        for x, title in zip(
            columns,
            (
                "Queued",
                "Stops",
                "Wait (veh-ticks)",
                "Spillback (ticks)",
                "Exited",
                "Unfinished",
            ),
            strict=True,
        ):
            self.text(x, 641, title, 14, MUTED, True, "e")
        for i, ((name, a), (_, b)) in enumerate(
            zip(approach_rows(original), approach_rows(actual), strict=True)
        ):
            y = 666 + i * 29
            if i % 2 == 0:
                self.rect(15, y - 13, 867, 27, "#eff3ee")
            self.text(25, y, name, 15, INK, True)
            for key, x in zip(keys, columns, strict=True):
                left, right = a[key], b[key]
                good = (right > left) if key == "completed" else (right < left)
                color = MUTED if left == right else TEAL if good else RUST
                self.text(
                    x, y, f"{fmt(left)}  →  {fmt(right)}", 15, color, left != right, "e"
                )
        self.rect(900, 677, 436, 177, NAVY)
        self.text(
            930,
            705,
            f"All {actual['requested']} trips   ·   Tick {index // STEPS}",
            18,
            PAPER,
            True,
        )
        self.text(1306, 705, "Auto → applied", 14, MINT, True, "e")
        a, b = totals(original), totals(actual)
        for i, (key, title) in enumerate(
            (
                ("waiting", "Total wait"),
                ("completed", "Finished"),
                ("unfinished", "Unfinished"),
            )
        ):
            y = 743 + i * 28
            self.text(930, y, title, 15, PAPER)
            self.text(1306, y, f"{fmt(a[key])}  →  {fmt(b[key])}", 17, MINT, True, "e")
        self.text(
            930,
            830,
            "Each trip counts once, even if it crosses both lights.",
            14,
            PAPER,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    root = tk.Tk()
    SignalWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
