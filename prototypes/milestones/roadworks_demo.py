"""Watch queues reach a junction, then replay both cases across processes."""

import argparse
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from roadworks_bridge import ACCESS_LIMIT, CLOSE, REOPEN
from roadworks_playback import Playback
from roadworks_study import CASES, TICKS, Study, compare
from roadworks_view import RoadworksView

W, H = 1320, 858
LIGHT = "#eff3ed"
SOFT = "#deebe5"
SLATE = "#244652"
GOLD = "#ffc65a"
BLUE = "#325e92"
NAME = {"open": "Both lanes open", "works": "Roadworks"}
ROUTE = {"bay": "Bay", "gate": "Golden Gate", None: "No route"}


class RoadworksWindow:
    def __init__(self, root, seed=42, *, study=None):
        self.root = root
        root.title("CitiesSpire  ·  Roadworks")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.box(0, 0, W, H, NAVY)
        self.text(660, 396, "CitiesSpire", 30, MINT, True, "center")
        self.text(
            660,
            442,
            "Simulating the same traffic with and without roadworks…",
            18,
            PAPER,
            False,
            "center",
        )
        root.update_idletasks()
        self.study = study or Study(seed)
        self.p = Playback(self.study)
        self.reader = start_for_window(self.p.trace, window=self)
        self.map = RoadworksView(self.view, self.scale)
        self.map.canvas.place(x=0, y=self.px(123))
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = self.timer = self.poll = None
        self.error = None
        self.speed = 2
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        for i, n in enumerate((1, 2, 4), 1):
            root.bind(str(i), lambda _, r=n: self.rate(r))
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
            fill=color,
            outline="",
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
            text=label,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, w, label, action, *, active=False, dark=False, h=36):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, action))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for left, top, right, bottom, fn in self.buttons:
            if left <= x < right and top <= y < bottom:
                fn()
                return
        if 880 <= x <= 1290 and 303 <= y <= 425:
            self.seek(
                round((x - 880) / 410 * max(a.end for a in self.study.arms.values()))
            )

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
        self.pool.shutdown(wait=True)
        self.root.destroy()

    def select(self, case):
        if self.p.arm.case != case:
            self.stop_timer()
            self.p.select(case)
            self.draw()

    def seek(self, tick):
        self.stop_timer()
        self.p.seek(tick)
        self.draw()

    def focus(self, n):
        self.p.follow(n)
        self.draw()

    def find(self):
        self.stop_timer()
        self.p.find()
        self.draw()

    def play(self):
        self.stop_timer()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(28, self.pulse)

    def rate(self, n):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / n
        self.speed = n
        self.draw()

    def pulse(self):
        self.timer = None
        if not self.p.running:
            return
        elapsed = (time.perf_counter() - self.anchor) * self.speed
        if elapsed >= 1:
            self.anchor += int(elapsed) / self.speed
            self.p.seek(self.p.tick + int(elapsed), guided=True)
            self.draw()
        else:
            self.map.draw(self.p.display(elapsed), self.p.identity)
        if self.p.running:
            self.timer = self.root.after(28, self.pulse)

    def check(self):
        if self.future:
            return
        if self.p.running:
            self.play()
        self.error = None
        self.p.proof = None
        self.future = self.pool.submit(compare, self.study)
        self.check_result()

    def check_result(self):
        self.poll = None
        assert self.future is not None
        if not self.future.done():
            self.poll = self.root.after(125, self.check_result)
        else:
            future, self.future = self.future, None
            try:
                self.p.record_check(future.result())
            except (RuntimeError, ValueError, OSError, EOFError) as exc:
                self.error = f"Worker check stopped ({type(exc).__name__}). Try again."
        self.draw()

    def draw(self):
        p = self.p
        self.buttons = []
        self.view.delete("all")
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.box(23 + i * 10, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(224, 32, "Roadworks", 18, MINT)
        self.text(
            383,
            32,
            "Running" if p.running else "Complete" if p.complete else "Paused",
            16,
            GOLD,
            True,
        )
        self.text(494, 32, f"Tick {p.tick} / {p.arm.end}", 16, PAPER)
        self.button(
            681,
            14,
            106,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play,
            dark=True,
            active=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                800 + 60 * i,
                14,
                53,
                f"{n}×",
                lambda r=n: self.rate(r),
                dark=True,
                active=self.speed == n,
            )
        self.button(993, 14, 87, "Start", lambda: self.seek(0), dark=True)
        self.button(
            1090,
            14,
            99,
            f"Tick {TICKS}",
            lambda: self.seek(TICKS),
            dark=True,
            active=p.tick == TICKS,
        )
        self.button(
            1199,
            14,
            98,
            "Final",
            lambda: self.seek(p.arm.end),
            dark=True,
            active=p.complete,
        )
        self.box(0, 64, 850, 59, LIGHT)
        for i, case in enumerate(CASES):
            self.button(
                20 + i * 174,
                75,
                164,
                NAME[case],
                lambda c=case: self.select(c),
                active=case == p.arm.case,
            )
        for i, (label, tick) in enumerate(
            (("Closure", CLOSE), ("Queue", self.study.pressure), ("Reopen", REOPEN))
        ):
            self.button(
                393 + 149 * i,
                75,
                137,
                f"{label}  {tick}",
                lambda k=tick: self.seek(k),
                active=p.tick == tick,
            )
        self.map.draw(p.current, p.identity)
        self.box(850, 64, 470, H - 64, LIGHT)
        self.box(850, 64, 1, H - 64, LINE)
        self.live()
        self.chart()
        self.table()
        self.details()

    def live(self):
        p = self.p
        f = p.current
        c = f["counts"]
        label = (
            "Both lanes open"
            if not f["works"]
            else "Lane closed"
            if f["closed"]
            else "Lane reopened"
            if p.tick >= REOPEN
            else "Before closure"
        )
        self.text(878, 97, label, 23, RUST if f["closed"] else TEAL, True)
        self.text(1290, 98, f"Seed {self.study.seed}", 14, MUTED, True, "e")
        hint = (
            f"Outbound Bay lane 2 closes at {CLOSE}, reopens at {REOPEN}."
            if f["works"]
            else "Open throughout. Jump to the same comparison ticks."
        )
        self.text(879, 132, hint, 15, MUTED)
        for i, (value, title) in enumerate(
            (
                (c["blocked"], "Held on deck"),
                (c["entry"], "At entry"),
                (c["completed"], "Finished"),
            )
        ):
            x = 881 + 145 * i
            self.text(x, 175, str(value), 26, RUST if not i else INK, True)
            self.text(x, 204, title, 14, MUTED)
        self.text(
            879,
            235,
            f"Approach spaces used   ·   Out {f['access_used']['out']}/{ACCESS_LIMIT}    In {f['access_used']['in']}/{ACCESS_LIMIT}",
            15,
            INK,
            True,
        )
        held = len(f["held_at_green"])
        self.text(
            879,
            260,
            f"{held} held at green this tick   ·   {c['handed_off']} handoffs so far",
            14,
            RUST if held else MUTED,
        )

    def chart(self):
        p = self.p
        self.text(879, 292, "Held on the bridges", 17, INK, True)
        self.text(1290, 292, "Click to seek", 14, MUTED, False, "e")
        end = max(r.end for r in self.study.arms.values())
        peak = max(
            1,
            max(
                f["counts"]["blocked"]
                for r in self.study.arms.values()
                for f in r.frames
            ),
        )
        x, y, w, h = 880, 316, 410, 94
        self.box(x, y, w, h, PAPER)
        self.box(x + CLOSE * w / end, y, (REOPEN - CLOSE) * w / end, h, "#f7e7c7")
        for case, color in (("open", BLUE), ("works", RUST)):
            coords = []
            for f in self.study.arms[case].frames:
                coords.extend(
                    (
                        self.px(x + w * f["tick"] / end),
                        self.px(y + h - f["counts"]["blocked"] * h / peak),
                    )
                )
            self.view.create_line(*coords, fill=color, width=max(1, self.px(2)))
        self.box(x + w * p.tick / end - 1, y - 3, 2, h + 6, TEAL)
        self.text(x, 430, "Open", 14, BLUE, True)
        self.text(x + 76, 430, "Roadworks", 14, RUST, True)
        self.text(1290, 430, "Shaded = closure period", 14, MUTED, False, "e")
        self.text(
            880, 466, "Full exits stop traffic on the deck. A full approach", 14, INK
        )
        self.text(880, 487, "can hold a driver at green until a space opens.", 14, INK)

    def table(self):
        p = self.p
        self.box(0, 523, 850, 1, LINE)
        self.text(
            21, 550, f"{len(self.study.requests)} identical requests", 19, INK, True
        )
        self.text(
            829,
            550,
            "Peak counts through tick 90   ·   Trip times through final exit",
            14,
            MUTED,
            False,
            "e",
        )
        self.box(20, 576, 810, 31, NAVY)
        self.text(32, 591, "PLAN", 12, PAPER, True)
        self.text(212, 591, "AT TICK 90", 12, MINT, True)
        self.text(565, 591, "FULL RUN", 12, MINT, True)
        cols = (
            (225, "Done"),
            (289, "Left"),
            (375, "No route"),
            (452, "Exits/t"),
            (531, "Peak held"),
            (621, "Mean"),
            (698, "p95"),
            (817, "Total wait"),
        )
        for x, label in cols:
            self.text(x, 624, label, 13, MUTED, True, "e")
        for i, case in enumerate(CASES):
            m = self.study.arms[case]
            s = m.stats
            selected = p.arm == m
            y = 642 + i * 41
            self.box(20, y, 810, 37, "#dbf1e8" if selected else LIGHT)
            if selected:
                self.box(20, y, 4, 37, TEAL)
            self.buttons.append((20, y, 830, y + 37, lambda k=case: self.select(k)))
            self.text(32, y + 18, NAME[case], 15, INK, True)
            values = (
                s["at_90"],
                s["checkpoint"]["unfinished"],
                s["unserved"],
                f"{s['exits_per_tick']:.3f}",
                s["peak_blocked"],
                f"{s['mean']:.2f}",
                f"{s['p95']:.2f}",
                f"{s['waiting']:.1f}",
            )
            for (x, _), v in zip(cols, values, strict=True):
                self.text(x, y + 18, str(v), 14, INK, selected, "e")
        self.text(
            22,
            742,
            "Exits/t counts finished trips per tick. Trip times are ticks. Total wait is stopped vehicle-ticks.",
            14,
            MUTED,
        )
        self.text(
            22,
            777,
            f"{len(self.study.switched)} drivers took a different bridge across plans.",
            17,
            TEAL,
            True,
        )
        self.text(
            22,
            805,
            f"{len(self.study.works.rerouted)} already committed to Bay switched at the closure. Other drivers chose at departure or after a signal.",
            14,
            INK,
        )
        self.text(
            22,
            832,
            "Storage is measured in vehicle slots. The two directions have separate queues and unchanged signal timing.",
            14,
            MUTED,
        )

    def details(self):
        p = self.p
        self.box(850, 523, 470, H - 523, NAVY)
        identity = p.identity
        t = p.arm.by_id[identity]
        self.text(
            878,
            553,
            f"{t['kind'].title()} #{t['slot']}   ·   {t['purpose'].title()}",
            18,
            PAPER,
            True,
        )
        self.button(1195, 536, 41, "‹", lambda: self.focus(-1), dark=True, h=32)
        self.button(1248, 536, 41, "›", lambda: self.focus(1), dark=True, h=32)
        for i, arm in enumerate((self.study.base, self.study.works)):
            y = 594 + i * 28
            color = MINT if p.arm == arm else PAPER
            self.text(879, y, NAME[arm.case], 15, color, True)
            self.text(1051, y, ROUTE[arm.routes.get(identity)], 15, color)
            travel = arm.travel.get(identity)
            self.text(
                1290,
                y,
                "—" if travel is None else f"{travel:.2f} ticks",
                15,
                color,
                True,
                "e",
            )
        self.button(879, 646, 171, "Find handoff", self.find, dark=True)
        self.text(1290, 664, "Cyan follows your vehicle", 14, PAPER, False, "e")
        self.box(879, 701, 411, 1, SLATE)
        self.button(
            879,
            721,
            189,
            "Running…" if self.future else "Check 2 workers",
            self.check,
            dark=True,
            active=True,
        )
        self.text(1290, 739, "Both plans   ·   Every turn", 14, PAPER, False, "e")
        proof = p.proof
        if self.error:
            first, second = self.error, "No verified comparison."
        elif self.future:
            first, second = (
                "Replaying both plans on two local processes…",
                "The simulation clock is independent of runtime.",
            )
        elif proof and proof["identical"]:
            first = f"{proof['matched']} / {proof['total']} records identical"
            one, two = (
                sum(r[k] for r in proof["runs"].values()) for k in ("one_ms", "two_ms")
            )
            second = (
                f"Advance time    1 worker {one:.0f} ms    ·    2 workers {two:.0f} ms"
            )
        elif proof:
            diff = proof["first_difference"]
            first, second = (
                f"Mismatch in {diff['case']} at tick {diff['tick']}",
                "The first differing records were saved.",
            )
        else:
            first, second = (
                "Do the queues survive a worker handoff?",
                "Compare the same inputs with one and two workers.",
            )
        self.text(
            879, 788, first, 16, MINT if proof and proof["identical"] else GOLD, True
        )
        self.text(879, 817, second, 14, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true", help="Start in the taskbar")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    RoadworksWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
