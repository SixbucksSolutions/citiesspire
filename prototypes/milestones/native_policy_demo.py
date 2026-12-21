"""Who gained time on the Bay Bridge? Inspect four matched full workdays."""

import argparse
import tkinter as tk
from functools import partial
from pathlib import Path

from comparison_window import GOLD, WASH, ComparisonWindow
from native_corridor_map import TEXT
from native_day_study import MIDNIGHT
from native_policy_map import draw_map
from native_policy_playback import Playback
from native_policy_study import MODES, PAIRS, TOTAL, Study, identity
from native_trip_demo import clock, duration
from replay_demo import CYAN, INK, NAVY, PAPER, RUST
from report_canvas import SLATE, TEAL

NAMES = {
    "mandatory": "Required only",
    "mixed": "Mixed",
    "toggle": "Mixed + one",
    "all": "All eligible",
}


def day_clock(elapsed):
    day, offset = divmod(elapsed, MIDNIGHT)
    return (f"D+{day} " if day else "") + clock(offset)


def saved(steps):
    if not steps:
        return "No change"
    return f"{abs(steps) / 12:,.2f} s {'earlier' if steps > 0 else 'later'}"


def aggregate(steps):
    if not steps:
        return "No change"
    return f"{abs(steps) / 12:,.2f} s {'saved' if steps > 0 else 'lost'}"


def tone(delta):
    return TEAL if delta > 0 else RUST if delta < 0 else SLATE


class NativePolicyWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "Pass lab", study, Playback, directory)

    def position_label(self):
        if self.p.panel != "One driver":
            return "Full day   ·   231,000 trips"
        if self.p.step + 1 >= MIDNIGHT:
            return day_clock(self.p.step + 1)
        return f"{day_clock(self.p.step + 1)}    ·    {self.p.step:,}"

    def choose(self, name):
        self.cancel()
        self.p.compare(name)
        self.draw()

    def check(self):
        self.cancel()
        self.p.verify()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        p = self.p
        pitch = 1280 // len(self.study.holds)
        for i, (label, step) in enumerate(self.study.holds.items()):
            self.button(
                24 + i * pitch,
                80,
                pitch - 8,
                label,
                partial(self.seek, step),
                active=p.step == step and p.panel == "One driver",
            )
        if (
            p.panel == "One driver"
            and p.phase not in ("midnight", "clear")
            and p.step <= self.study.holds.get("Arrivals", self.study.end)
        ):
            draw_map(self, self.study, p.step)
        else:
            self.network()
        self.box(24, 505, 1272, 59, WASH)
        for i, name in enumerate(PAIRS):
            self.button(
                34 + 151 * i,
                516,
                143,
                name,
                partial(self.choose, name),
                active=p.panel == name,
            )
        a, b = p.pair
        self.text(507, 535, f"{NAMES[a.mode]}   →   {NAMES[b.mode]}", 17, INK, True)
        ok = not p.proof or p.proof["verified"]
        label = "Rechecked" if p.proof else "Matched"
        result = (
            f"1 vs 2 workers    ·    {label} {self.study.matched:,}"
            if ok
            else "Replay check failed"
        )
        self.text(1278, 535, result, 16, TEAL if ok else RUST, True, "e")
        d = self.study.effects[p.panel]
        self.arrivals(a, b, d)
        self.selected(a, b, d)

    def arrivals(self, a, b, d):
        self.box(24, 577, 672, 279, WASH)
        self.text(44, 606, "All matched trips", 19, INK, True)
        self.text(674, 606, f"{TOTAL:,} arrivals", 16, SLATE, True, "e")
        for x, k, value, color in (
            (44, "Earlier", d.earlier, TEAL),
            (269, "Later", d.later, RUST),
            (496, "Same time", d.same, SLATE),
        ):
            self.text(x, 643, k, 15, color, True)
            self.text(x, 673, f"{value:,}", 24, color, True)
        self.box(44, 699, 630, 1, "#c2d8d3")
        for y, k, index in (
            (725, "Most time saved", d.best),
            (758, "Most time lost", d.worst),
        ):
            self.text(44, y, k, 16, SLATE)
            if index is None:
                self.text(674, y, "None", 16, SLATE, True, "e")
            else:
                direction, slot = identity(index)
                delta = a.exit[index] - b.exit[index]
                self.text(265, y, f"{direction.capitalize()} {slot:,}", 16, INK, True)
                self.text(674, y, saved(delta), 16, tone(delta), True, "e")
        for y, k, delta in (
            (795, "Everyone except this driver", d.net - d.selected),
            (830, "Net across all trips", d.net),
        ):
            self.text(44, y, k, 17, INK, True)
            self.text(674, y, aggregate(delta), 17, tone(delta), True, "e")

    def selected(self, a, b, d):
        self.box(710, 577, 586, 279, NAVY)
        self.text(730, 607, f"Westbound {self.study.slot:,}", 19, PAPER, True)
        self.text(1276, 607, saved(d.selected), 20, GOLD, True, "e")
        for x, case in ((1076, a), (1276, b)):
            self.text(x, 649, NAMES[case.mode], 15, TEXT, True, "e")
            row = case.focus
            for i, value in enumerate(
                (
                    day_clock(row[2] + 1),
                    duration(row[2] - row[0] + 1),
                    duration(row[5]),
                    f"{row[3]:,}",
                    str(row[6]),
                )
            ):
                self.text(x, 681 + i * 32, value, 16, PAPER, True, "e")
        for i, k in enumerate(
            ("Arrived", "Trip time", "Waiting", "Braking episodes", "Passes")
        ):
            self.text(730, 681 + i * 32, k, 16, TEXT)
        detail = "Full trip totals"
        if self.p.panel == "One driver" and b.events:
            truck = b.truck[b.events[0][0]][0]
            detail = f"Truck {truck:,}    {saved(a.exit[truck] - b.exit[truck])}"
        self.text(730, 838, detail, 15, GOLD, True)
        self.text(1276, 838, "← / →   One step", 14, TEXT, False, "e")

    def network(self):
        self.box(24, 144, 1272, 348, NAVY)
        self.text(44, 171, "All four workdays", 20, PAPER, True)
        self.text(
            1275,
            171,
            "225,040 cars   ·   5,960 trucks   ·   All arrived",
            16,
            TEXT,
            True,
            "e",
        )
        for x, name in (
            (377, "Passes"),
            (551, "Brake starts"),
            (719, "Peak waiting"),
            (875, "Wait (veh-h)"),
            (1049, "At midnight"),
            (1275, "Last exit"),
        ):
            self.text(x, 213, name, 15, TEXT, True, "e")
        self.text(44, 213, "Permission", 15, TEXT, True)
        for i, name in enumerate(MODES):
            y = 251 + 44 * i
            c = self.study.cases[name]
            active = c in self.p.pair
            if active:
                self.box(33, y - 19, 1254, 38, "#1d424d")
            col = CYAN if c is self.p.pair[1] else PAPER
            self.text(44, y, NAMES[name], 17, col, True)
            for x, n in (
                (377, c.pass_count),
                (551, c.starts),
                (719, c.peak),
                (1049, c.backlog),
            ):
                self.text(x, y, f"{n:,}", 17, col, active, "e")
            self.text(875, y, f"{c.waiting / 43200:,.2f}", 17, col, active, "e")
            self.text(1275, y, f"+{duration(c.clearance)}", 17, col, active, "e")
        self.text(
            44,
            429,
            "Waiting includes vehicles stopped on the road and those waiting to enter. Midnight counts all unfinished trips.",
            15,
            TEXT,
        )
        self.text(
            44,
            466,
            f"Mixed enables even slots. Mixed + one also enables west {self.study.slot:,}. Only cars with a safe return can pass.",
            16,
            GOLD,
            True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    try:
        study = Study(args.root)
    except (OSError, ValueError) as exc:
        parser.error(f"Comparison unavailable. {exc}")
    root = tk.Tk()
    NativePolicyWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
