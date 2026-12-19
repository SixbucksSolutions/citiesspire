"""Explore the same Bay Bridge workday under eight fixed lane allocations."""

import argparse
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from day_demand import DAY, DIRECTIONS
from day_flow import FREE_SECONDS, settings
from day_playback import Playback
from day_study import HOURS, MIDNIGHT, SPLITS, STEP, WIDTHS, Study, marginal, verify
from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

W, H = 1320, 874
SLATE = "#254856"
SOFT = "#deebe6"
WASH = "#eff3ed"
GOLD = "#ffcb73"
BLUE = "#3564a5"
AMBER = "#faebd2"
PERIODS = {"am": "AM peak", "pm": "PM peak", "day": "All day"}


def duration(seconds):
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02}m {s:02}s" if h else f"{m}m {s:02}s"


def saving(seconds):
    if seconds is None:
        return "Base"
    if seconds == 0:
        return "0 s"
    sign = "−" if seconds < 0 else ""
    v = abs(seconds)
    if v < 1:
        return sign + "<1 s"
    return sign + (f"{v:.1f} s" if v < 60 else f"{v / 60:,.1f} min")


def clock(second):
    hours, minute = divmod(second // 60, 60)
    return f"{hours:02}:{minute:02}"


class DayWindow:
    """A time cursor reads sampled queues. Full-cohort metrics always include the drain."""

    def __init__(self, root, seed=42, *, directory=None, study=None):
        self.root = root
        root.title("CitiesSpire  ·  Bay Bridge workday")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.directory = directory
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.reader = None
        self.checking = False
        self.status = "All widths and every trip"
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        if study is None:
            self.box(0, 0, W, H, NAVY)
            self.text(62, 352, "CitiesSpire   /   Bay Bridge workday", 31, MINT, True)
            self.text(
                62,
                415,
                "Running the same 231,000 trips through all eight lane plans…",
                21,
                PAPER,
            )
            self.wait(self.pool.submit(Study, seed), self.ready)
        else:
            self.ready(study)

    def wait(self, future, done):
        if not future.done():
            self.root.after(60, self.wait, future, done)
            return
        try:
            result = future.result()
        except Exception as exc:
            self.status = f"Failed · {type(exc).__name__}"
            self.checking = False
            if self.reader is None:
                self.text(62, 470, self.status, 18, GOLD, True)
            else:
                self.draw()
            raise
        done(result)

    def ready(self, study):
        self.p = Playback(study, self.directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        self.root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        self.draw()

    def close(self):
        if self.reader is not None:
            self.p.close()
            self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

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

    def button(self, x, y, w, label, fn, active=False, dark=False):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, 36, bg)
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

    def change(self, **kw):
        p = self.p
        p.show(
            kw.get("tick", p.tick),
            kw.get("west", p.west),
            kw.get("east", p.east),
            kw.get("direction", p.direction),
            kw.get("period", p.period),
        )
        self.draw()

    def select_width(self, west, east):
        self.change(west=west, east=east)

    def select_direction(self, direction):
        self.change(direction=direction)

    def select_period(self, period):
        self.change(period=period)

    def seek(self, tick):
        self.change(tick=max(0, min(tick, self.p.study.end)))

    def check(self):
        if self.checking:
            return
        self.checking = True
        self.status = "Replaying all plans…"
        self.draw()
        self.wait(self.pool.submit(verify, self.p.study, self.directory), self.checked)

    def checked(self, proof):
        self.checking = False
        self.status = (
            f"{proof['matched']}/{proof['total']} records matched"
            if proof["passed"]
            else f"Mismatch at {proof['matched']}"
        )
        self.p.checked(proof)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        p = self.p
        lanes = p.west if p.direction == "west" else p.east
        result = p.study.cases[p.direction, lanes]
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 23, PAPER, True)
        self.text(215, 32, "Bay Bridge workday", 19, MINT)
        for i, d in enumerate(DIRECTIONS):
            self.button(
                494 + i * 134,
                14,
                126,
                d.title() + "bound",
                lambda d=d: self.select_direction(d),
                d == p.direction,
                True,
            )
        for i, (period, label) in enumerate(PERIODS.items()):
            self.button(
                804 + i * 116,
                14,
                108,
                label,
                lambda period=period: self.select_period(period),
                p.period == period,
                True,
            )
        self.text(1293, 32, f"Seed {p.study.seed}", 15, PAPER, True, "e")
        self.box(0, 64, W, 62, WASH)
        self.text(24, 94, "Lanes    W + E", 16, INK, True)
        for i, (w, e) in enumerate(SPLITS):
            symmetric = w == e
            x = 160 + i * 88 if symmetric else 927 + (i - 6) * 133
            label = f"{w} + {e}" if symmetric else f"{w} W / {e} E"
            self.button(
                x,
                77,
                80 if symmetric else 125,
                label,
                lambda w=w, e=e: self.select_width(w, e),
                (w, e) == (p.west, p.east),
            )
        self.text(714, 94, "Same six lanes as 3 + 3", 15, MUTED, True)
        self.table(lanes)
        self.chart(result)
        self.detail(lanes, result)

    def table(self, lanes):
        p = self.p
        cases = p.study.cases
        start, stop = HOURS[p.period]
        self.text(24, 157, "What does the next lane save?", 21, INK, True)
        self.text(
            842,
            157,
            f"{p.direction.title()}bound   ·   Departures {start:02}:00–{stop:02}:00",
            15,
            TEAL,
            True,
            "e",
        )
        self.box(24, 183, 818, 31, NAVY)
        for x, label in (
            (40, "Lanes"),
            (121, "Mean trip"),
            (260, "Time saved per trip vs. one fewer lane"),
            (578, "Finished by midnight  /  requested"),
        ):
            self.text(x, 198, label, 13, PAPER, True)
        margins = [marginal(cases, p.direction, p.period, n) for n in WIDTHS]
        scale = 184 / max(1, max(abs(s or 0) for s in margins))
        for n, s in zip(WIDTHS, margins, strict=True):
            y = 214 + (n - 1) * 36
            m = cases[p.direction, n].groups[p.period]
            active = lanes == n
            if active or n % 2:
                self.box(24, y, 818, 36, SOFT if active else WASH)
            if active:
                self.box(24, y, 4, 36, TEAL)
            self.text(54, y + 17, str(n), 16, TEAL if active else INK, True)
            self.text(121, y + 17, f"{m.mean:,.2f} min", 15, INK, active)
            if s:
                self.box(260, y + 12, abs(s) * scale, 12, TEAL if s > 0 else RUST)
            self.text(
                555, y + 17, saving(s), 15, RUST if s and s < 0 else TEAL, True, "e"
            )
            self.box(578, y + 12, 96, 12, LINE)
            self.box(578, y + 12, 96 * m.by_midnight / m.count, 12, BLUE)
            self.text(
                823, y + 17, f"{m.by_midnight:,} / {m.count:,}", 15, INK, active, "e"
            )
        self.text(
            24,
            451,
            "From requested departure to final exit, including off-map waits and trips that finish after midnight.",
            14,
            MUTED,
        )
        self.box(24, 475, 818, 1, LINE)

    def chart(self, result):
        p = self.p
        clear = (result.finish + STEP - 1) // STEP
        end = max(MIDNIGHT, clear, p.tick)
        self.text(24, 505, "Queues through clearance", 20, INK, True)
        for i, (label, n) in enumerate(
            (("Morning", 32), ("Evening", 68), ("Midnight", MIDNIGHT), ("Clear", clear))
        ):
            self.button(
                404 + i * 112, 487, 103, label, lambda n=n: self.seek(n), p.tick == n
            )
        self.text(24, 548, "Before deck · includes off map", 14, BLUE, True)
        self.text(286, 548, "Far shore · includes held on deck", 14, RUST, True)
        self.text(
            842, 548, "All departures   /   15 min samples", 14, MUTED, False, "e"
        )
        left, right, top, bottom = 91, 825, 578, 716
        samples = result.frames[: end + 1]
        high = max(2, max(max(f.before, f.after) for f in samples))
        high += high % 2

        def x(i):
            return left + (right - left) * i / end

        for i in range(3):
            y = bottom - i * (bottom - top) / 2
            self.box(left, y, right - left, 1, LINE)
            self.text(left - 10, y, f"{i * high // 2:,}", 13, MUTED, False, "e")
        for k in range(0, end + 1, 24 if end < 170 else 48):
            self.text(x(k), 736, clock(k * STEP), 12, MUTED, False, "center")
        self.box(x(MIDNIGHT) - 1, top, 2, bottom - top, MUTED)
        for attr, color in (("before", BLUE), ("after", RUST)):
            points = [
                (
                    self.px(x(i)),
                    self.px(bottom - (bottom - top) * getattr(f, attr) / high),
                )
                for i, f in enumerate(samples)
            ]
            self.view.create_line(points, fill=color, width=self.px(2))
        self.box(x(p.tick) - 1, top - 4, 3, bottom - top + 8, TEAL)
        f = samples[p.tick]
        self.box(24, 760, 818, 64, WASH)
        for xx, label, value, color in (
            (39, "Elapsed", clock(f.second), TEAL),
            (165, "Before deck", f"{f.before:,}", BLUE),
            (305, "Of those, off map", f"{f.outside:,}", INK),
            (475, "Far shore", f"{f.after:,}", RUST),
            (600, "On roads", f"{f.on_road:,}", INK),
            (726, "Finished", f"{f.completed:,}", INK),
        ):
            self.text(xx, 776, label, 13, MUTED, True)
            self.text(xx, 802, value, 18, color, True)
        self.text(
            24,
            846,
            "Use ← / → to move 15 minutes. The vertical grey line marks midnight. Clear jumps to the first empty sample.",
            14,
            MUTED,
        )

    def detail(self, lanes, result):
        p = self.p
        cfg = settings(p.direction, lanes)
        m = result.groups[p.period]
        limit = min(
            (cfg["feeder_vph"], "Approach"),
            (cfg["exit_vph"], "Receiving roads"),
            (cfg["lane_vph"] * lanes, "Deck"),
        )
        self.box(866, 126, 454, 423, WASH)
        self.text(
            890,
            156,
            f"{p.direction.title()}bound  /  {lanes} {'lane' if lanes == 1 else 'lanes'}",
            21,
            INK,
            True,
        )
        self.text(890, 193, "Assumed capacity in cars per hour", 15, MUTED)
        for x, label, v in (
            (890, "Approach", cfg["feeder_vph"]),
            (1036, "Deck", cfg["lane_vph"] * lanes),
            (1163, "Receiving roads", cfg["exit_vph"]),
        ):
            color = RUST if label == limit[1] else INK
            self.text(x, 223, label, 14, color, True)
            self.text(x, 253, f"{v:,}", 22, color, True)
        self.box(890, 281, 406, 38, AMBER)
        self.text(903, 299, f"Lowest capacity   /   {limit[1]}", 16, INK, True)
        self.text(
            890, 354, f"{PERIODS[p.period]}   ·   Mean minutes per trip", 17, INK, True
        )
        for i, (label, minutes) in enumerate(
            (
                ("Free travel", FREE_SECONDS / 60),
                ("Wait outside the approach", m.outside / m.count / 60),
                ("Wait on the approach", (m.before - m.outside) / m.count / 60),
                ("Wait for the far shore and exit", m.after / m.count / 60),
                ("End to end", m.mean),
            )
        ):
            y = 390 + 32 * i
            if i == 4:
                self.box(890, y - 16, 406, 1, LINE)
            self.text(890, y, label, 15, INK, i == 4)
            self.text(
                1294, y, f"{minutes:,.2f}", 16, TEAL if i == 4 else INK, True, "e"
            )
        self.box(866, 549, 454, H - 549, NAVY)
        self.text(890, 580, "Both directions   /   Full day", 19, PAPER, True)
        self.text(
            890,
            611,
            "231,000 requests   ·   5,960 trucks   ·   All served",
            15,
            MINT,
            True,
        )
        both = p.study.combined(p.west, p.east)
        mean = both["travel_s"] / both["requested"] / 60
        for i, (label, value) in enumerate(
            (
                ("Finished by midnight", f"{both['completed_at_midnight']:,}"),
                ("Still waiting or travelling", f"{both['unfinished_at_midnight']:,}"),
                (
                    "Time to clear after midnight",
                    duration(max(0, both["last_exit_s"] - DAY)),
                ),
                ("Mean trip across both directions", f"{mean:,.2f} min"),
            )
        ):
            self.text(890, 646 + 28 * i, label, 15, PAPER)
            self.text(1294, 646 + 28 * i, value, 16, PAPER, True, "e")
        self.text(
            890, 768, "Caltrans 2024 annual average   ·   Fixed demand", 15, GOLD, True
        )
        self.text(
            890,
            792,
            "Synthetic hourly profile   ·   Uncalibrated queue model",
            14,
            PAPER,
        )
        self.button(890, 816, 149, "Check replay", self.check, not self.checking, True)
        self.text(1294, 833, self.status, 14, MINT, True, "e")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    DayWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
