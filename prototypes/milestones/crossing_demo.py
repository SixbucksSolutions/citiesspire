"""Interactive bridge capacity and route choice replay."""

import argparse
import time
import tkinter as tk

from crossing_playback import CrossingPlayback
from crossing_study import CASES, NAMES, STEPS, TICKS, Experiment
from crossing_view import CrossingView
from demo_window import Anchor, fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, TEAL

W, H = 1320, 850
SLATE = "#244652"
AMBER = "#f8bf66"
RUST = "#ad4b29"
BLUE = "#325e92"
SOFT = "#dfece6"
LIGHT = "#f1f4ef"
TITLES = {
    "base": "Bay Bridge only",
    "wide": "Wider Bay Bridge",
    "gate": "Both crossings",
}
DESIGN = {
    "base": "Bay · 2 lanes each way",
    "wide": "Bay · 3 lanes each way",
    "gate": "Bay + Golden Gate · 2 lanes each way on each",
}
ROADS = {"bay": "Bay Bridge", "gate": "Golden Gate", None: "No route"}


def number(x):
    return "—" if x is None else f"{x:.2f}"


class CrossingWindow:
    def __init__(self, root, seed=42, *, experiment=None):
        self.root = root
        root.title("CitiesSpire  ·  Bridge choices")
        root.resizable(False, False)
        self.scale = fit_demo(root, W, H, margin=(40, 96))
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.rect(0, 0, W, H, NAVY)
        self.text(W / 2, 384, "CitiesSpire", 32, MINT, True, "center")
        self.text(
            W / 2,
            437,
            "Running the same trips across three bridge plans…",
            18,
            PAPER,
            False,
            "center",
        )
        root.update_idletasks()
        self.exp = experiment or Experiment(seed)
        self.player = CrossingPlayback(self.exp)
        self.reader = start_for_window(self.player.trace, window=self)
        self.map = CrossingView(self.view, self.scale)
        self.map.canvas.place(x=0, y=self.px(136))
        self.timer = None
        self.speed = 2
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Left>", lambda _: self.seek(self.player.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.player.tick + 1))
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
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            anchor=anchor,
            fill=color,
        )

    def button(self, x, y, w, label, action, *, h=36, dark=False, selected=False):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if selected:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.rect(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, action))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for a, b, c, d, action in self.buttons:
            if a <= x < c and b <= y < d:
                action()
                return
        if 889 <= x <= 1291 and 307 <= y <= 446:
            self.seek(round((x - 889) * self.player.arm.end / 402))

    def stop_timer(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop_timer()
        self.player.finish("window_close")
        self.reader.set()
        self.root.destroy()

    def switch(self, case):
        if case != self.player.arm.case:
            self.stop_timer()
            self.player.select(case)
            self.draw()

    def toggle(self):
        self.stop_timer()
        self.player.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.player.running:
            self.timer = self.root.after(33, self.pulse)

    def rate(self, n):
        if self.player.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / n
        self.speed = n
        self.draw()

    def pulse(self):
        self.timer = None
        p = self.player
        if not p.running:
            return
        elapsed = (time.perf_counter() - self.anchor) * self.speed
        if elapsed >= 1:
            self.anchor += int(elapsed) / self.speed
            p.seek(p.tick + int(elapsed), guided=True)
            self.draw()
        else:
            self.map.draw(p.arm.case, p.display(elapsed), p.identity)
        if p.running:
            self.timer = self.root.after(33, self.pulse)

    def seek(self, tick):
        self.stop_timer()
        self.player.seek(tick)
        self.draw()

    def restart(self):
        self.stop_timer()
        self.player.start(self.player.arm.case)
        self.draw()

    def follow(self, direction):
        self.player.follow(direction)
        self.draw()

    def find(self):
        p = self.player
        slots = [
            f["tick"]
            for f in p.arm.result.frames
            if any(
                v["id"] == p.identity and v["stage"] == "bridge" for v in f["vehicles"]
            )
        ]
        if slots:
            self.seek(slots[len(slots) // 2])

    def draw(self):
        p = self.player
        self.buttons = []
        self.view.delete("all")
        self.rect(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.rect(24 + i * 10, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(221, 32, "Bridge choices", 18, MINT)
        status = "Running" if p.running else "Complete" if p.complete else "Paused"
        self.text(432, 32, status, 16, AMBER if not p.running else MINT, True)
        self.text(549, 32, f"Tick {p.tick} / {p.arm.end}", 16, PAPER)
        self.button(
            718,
            14,
            110,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.toggle,
            dark=True,
            selected=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                842 + i * 60,
                14,
                53,
                f"{n}×",
                lambda rate=n: self.rate(rate),
                dark=True,
                selected=self.speed == n,
            )
        self.button(1040, 14, 106, "Restart", self.restart, dark=True)
        self.button(
            1157, 14, 137, "Last arrival", lambda: self.seek(p.arm.end), dark=True
        )
        self.rect(0, 64, 860, 72, LIGHT)
        for i, case in enumerate(CASES):
            self.button(
                22 + i * 211,
                80,
                199,
                NAMES[case],
                lambda c=case: self.switch(c),
                h=40,
                selected=p.arm.case == case,
            )
        self.text(
            835, 99, f"Seed {self.exp.seed}   ·   Fixed lights", 14, MUTED, True, "e"
        )
        self.map.draw(p.arm.case, p.frame, p.identity)
        self.rect(860, 64, 460, H - 64, LIGHT)
        self.rect(860, 64, 1, H - 64, LINE)
        self.live()
        self.chart()
        self.table()
        self.trip()

    def live(self):
        p = self.player
        case = p.arm.case
        now = p.arm.trend[p.tick]
        self.text(887, 100, TITLES[case], 23, INK, True)
        self.text(
            1292, 100, "LIVE" if p.running else f"TICK {p.tick}", 14, TEAL, True, "e"
        )
        self.text(887, 130, DESIGN[case], 15, MUTED)
        for i, (key, title) in enumerate(
            (
                ("entry", "At entry"),
                ("after", "Stopped after"),
                ("completed", "Finished"),
            )
        ):
            x = 889 + 142 * i
            self.text(
                x,
                176,
                str(now[key]),
                30,
                RUST if not i else BLUE if i == 1 else TEAL,
                True,
            )
            self.text(x, 208, title, 15, MUTED)
        self.text(
            888,
            243,
            f"{now['unfinished']} unfinished   ·   {now['unserved']} unserved   ·   {now['feeder']} stopped upstream",
            14,
            MUTED,
        )
        self.rect(886, 265, 407, 1, LINE)

    def chart(self):
        p = self.player
        self.text(888, 290, "Where vehicles wait", 17, INK, True)
        self.text(1292, 290, "Click to seek", 14, MUTED, False, "e")
        x, y, w, h = 889, 314, 402, 100
        peak = max(
            1,
            max(
                max(t["entry"], t["after"])
                for m in self.exp.arms.values()
                for t in m.trend
            ),
        )
        self.rect(x, y, w, h, PAPER)
        for key, color in (("entry", RUST), ("after", BLUE)):
            coords = []
            for t in p.arm.trend:
                coords.extend(
                    [
                        self.px(x + w * t["tick"] / p.arm.end),
                        self.px(y + h - t[key] * h / peak),
                    ]
                )
            self.view.create_line(*coords, fill=color, width=max(1, self.px(2)))
        self.rect(x + w * TICKS / p.arm.end - 1, y, 1, h, "#a4b5af")
        self.rect(x + w * p.tick / p.arm.end - 1, y - 3, 2, h + 6, TEAL)
        self.text(x, 435, "Entry queue", 14, RUST, True)
        self.text(x + 122, 435, "After bridge", 14, BLUE, True)
        self.text(x + w, 435, f"Scale   0–{peak}", 14, MUTED, False, "e")
        for xx, width, title, tick in (
            (888, 128, "Peak entry", p.arm.peak("entry")["tick"]),
            (1025, 128, "Peak after", p.arm.peak("after")["tick"]),
            (1162, 130, f"Tick {TICKS}", TICKS),
        ):
            self.button(xx, 460, width, title, lambda k=tick: self.seek(k))
        self.text(
            889,
            518,
            "Play pauses at the entry queue peak and at tick 90.",
            14,
            MUTED,
        )

    def table(self):
        p = self.player
        self.rect(0, 541, 860, 1, LINE)
        self.text(24, 567, f"Same {len(self.exp.requests)} requests", 19, INK, True)
        self.text(
            837,
            567,
            "Select a plan to compare its replay. Both directions included.",
            14,
            MUTED,
            False,
            "e",
        )
        self.rect(22, 593, 816, 31, NAVY)
        self.text(34, 608, "PLAN", 12, PAPER, True)
        self.text(181, 608, "THROUGH TICK 90", 12, MINT, True)
        self.text(651, 608, "FULL TRIPS", 12, MINT, True)
        headings = (
            (231, "Done"),
            (309, "Left"),
            (400, "No route"),
            (478, "Exits/t"),
            (553, "Entry ↑"),
            (622, "After ↑"),
            (716, "Mean"),
            (817, "p95"),
        )
        for x, label in headings:
            self.text(x, 642, label, 14, MUTED, True, "e")
        for i, case in enumerate(CASES):
            y = 657 + 38 * i
            s = self.exp.arms[case].stats
            active = case == p.arm.case
            self.rect(22, y, 816, 35, "#d8f1e7" if active else LIGHT)
            if active:
                self.rect(22, y, 4, 35, TEAL)
            self.buttons.append((22, y, 838, y + 35, lambda k=case: self.switch(k)))
            self.text(34, y + 17, NAMES[case], 15, INK, True)
            values = (
                s["completed"],
                s["unfinished"],
                s["unserved"],
                f"{s['exits_per_tick']:.3f}",
                s["entry_peak"],
                s["after_peak"],
                number(s["matched_mean"]),
                number(s["matched_p95"]),
            )
            for (x, _), value in zip(headings, values, strict=True):
                self.text(x, y + 17, str(value), 15, INK, active, "e")
        self.text(
            24,
            795,
            "↑  Peak stopped vehicles at bridge entry or after crossing. Exits/t counts finished trips per tick.",
            14,
            MUTED,
        )
        self.text(
            24,
            822,
            "Mean and p95 measure request to final exit in ticks. No queues can back onto the bridge yet.",
            14,
            MUTED,
        )

    def trip(self):
        p = self.player
        s = p.arm.stats
        n = s["requested"]
        self.rect(860, 541, 460, H - 541, NAVY)
        self.text(889, 570, "Route choice", 18, PAPER, True)
        self.text(1292, 570, "Full run", 14, MINT, True, "e")
        start = 889
        for key, color in (("bay", MINT), ("gate", AMBER)):
            width = 402 * s["routes"][key]["assigned"] / max(1, n)
            self.rect(start, 595, width, 8, color)
            start += width
        for i, (key, color) in enumerate((("bay", MINT), ("gate", AMBER))):
            row = s["routes"][key]
            label = f"{ROADS[key]}   {row['assigned']}   ·   {row['assigned'] / max(1, n):.0%}"
            self.text(889 + i * 195, 623, label, 14, color, True)
        self.text(
            889,
            650,
            f"{s['faster']} faster   ·   {s['slower']} slower   ·   {s['paired']} paired with baseline",
            14,
            PAPER,
        )
        self.rect(889, 670, 402, 1, SLATE)
        identity = p.identity
        trip = p.arm.by_id[identity]
        self.text(
            889,
            698,
            f"{trip['kind'].title()} #{trip['slot']}   ·   {'Outbound' if trip['direction'] == 'out' else 'Inbound'}",
            17,
            PAPER,
            True,
        )
        self.button(1196, 682, 43, "‹", lambda: self.follow(-1), dark=True, h=32)
        self.button(1249, 682, 43, "›", lambda: self.follow(1), dark=True, h=32)
        route = p.arm.routes.get(identity)
        current = next((v for v in p.frame["vehicles"] if v["id"] == identity), None)
        if current:
            status = {
                "approach": "Approaching",
                "waiting": "Queued",
                "bridge": "Crossing",
                "downstream": "After crossing",
            }[current["stage"]]
        else:
            status = (
                "Unserved"
                if identity in p.arm.result.unserved
                else "Not started"
                if trip["arrival"] > p.tick
                else "Finished"
            )
        chosen = route if current is None else current["route"]
        title = (
            "Pending" if chosen is None or trip["arrival"] > p.tick else ROADS[chosen]
        )
        self.text(889, 735, f"{title}    ·    {status}", 16, MINT, True)
        self.button(1143, 716, 149, "Find on bridge", self.find, dark=True)
        estimates = p.arm.forecasts.get(identity, {})
        caption = "   ·   ".join(
            f"{ROADS[r]} {value:.1f}" for r, value in estimates.items()
        )
        self.text(889, 765, "Choice estimate to far shore    " + caption, 13, PAPER)
        for i, case in enumerate(CASES):
            m = self.exp.arms[case]
            x = 889 + i * 139
            self.text(x, 795, ("Baseline", "Wider Bay", "Both")[i], 14, PAPER)
            travel = m.travel.get(identity)
            self.text(
                x,
                821,
                "—" if travel is None else f"{travel / STEPS:.2f} ticks",
                15,
                MINT if case == p.arm.case else PAPER,
                True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    root = tk.Tk()
    CrossingWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
