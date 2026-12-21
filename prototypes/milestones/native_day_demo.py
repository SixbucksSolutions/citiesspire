"""Inspect the recorded native Bay Bridge workday and its final clearance."""

import argparse
import tkinter as tk
from functools import partial
from pathlib import Path

from comparison_window import GOLD, WASH, ComparisonWindow
from native_corridor_map import DIVIDER, ROAD, STOPPED, TEXT, smooth
from native_day_playback import Playback
from native_day_study import Study
from replay_demo import CYAN, INK, NAVY, PAPER, RUST
from report_canvas import SLATE, TEAL

# Each cell covers 240 m of deck. The two directions have opposite travel order.
LEFT, CELL = 255, 27
SHADES = (ROAD, "#397b89", "#49b7bb", CYAN)


def clock(steps):
    seconds = steps // 12
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def total(frame, key):
    return sum(row[key] for row in frame["counts"])


class NativeDayWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "Day lab", study, Playback, directory)

    def position_label(self):
        return f"{clock(self.p.current['elapsed'])}   /   {clock(self.study.frames[-1]['elapsed'])}"

    def check(self):
        self.cancel()
        self.p.verify()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (label, step) in enumerate(self.study.holds.items()):
            self.button(
                24 + 134 * i,
                80,
                126,
                label,
                partial(self.seek, step),
                active=self.p.step == step,
            )
        self.text(1296, 98, "← / →   Move one sample", 15, SLATE, True, "e")
        self.corridor()
        self.history()
        self.ledger()
        self.clearance()
        self.performance()
        self.replay()

    def line(self, points, color, width):
        self.view.create_line(
            *(self.px(v) for point in points for v in point),
            fill=color,
            width=max(1, self.px(width)),
        )

    def corridor(self):
        frame = self.p.current
        self.box(24, 146, 1272, 283, NAVY)
        self.text(44, 172, "Bay Bridge    /    7.2 km deck", 19, PAPER, True)
        self.text(660, 172, "YERBA BUENA ISLAND", 14, TEXT, True, "center")
        self.text(
            1275, 172, "Synthetic workday    ·    Fixed routes", 15, TEXT, False, "e"
        )
        self.text(44, 205, "SAN FRANCISCO", 14, TEXT, True)
        self.text(1275, 205, "OAKLAND", 14, TEXT, True, "e")
        for x in (LEFT, 597, 723, LEFT + 30 * CELL):
            self.box(x - 1, 213, 2, 153, DIVIDER)
        for side, top in enumerate((218, 298)):
            west = side == 0
            # Aggregates count each physical link once, including shared paths.
            shore = [0, 0]
            for link, (active, stopped) in zip(
                self.study.networks[side]["links"],
                frame["link_counts"][side],
                strict=True,
            ):
                key = link["key"]
                if ".deck." in key:
                    continue
                if ".ybi." in key:
                    self.island(west, key.endswith(".entry"), active, stopped)
                    continue
                sf = ".sf." in key
                shore[0 if sf else 1] += active
            self.text(
                44,
                top + 15,
                "←  Westbound" if west else "Eastbound  →",
                17,
                PAPER,
                True,
            )
            self.text(
                1275,
                top + 15,
                "From Oakland" if west else "To Oakland",
                17,
                PAPER,
                True,
                "e",
            )
            for x, count, source in ((44, shore[0], not west), (1275, shore[1], west)):
                self.text(
                    x,
                    top + 43,
                    f"{count:,} on {'approach' if source else 'exit'} links",
                    15,
                    TEXT,
                    False,
                    "w" if x == 44 else "e",
                )
            for lane, cells in enumerate(frame["flow"][side]):
                y = top + lane * 13
                for i, (active, stopped) in enumerate(cells):
                    x = LEFT + (29 - i if west else i) * CELL
                    shade = (
                        0
                        if not active
                        else 1
                        if active <= 4
                        else 2
                        if active <= 9
                        else 3
                    )
                    self.box(x + 1, y, CELL - 2, 11, SHADES[shade])
                    if stopped:
                        self.box(x + 1, y + 7, CELL - 2, 4, STOPPED)
        self.text(44, 408, "Vehicles per 240 m", 15, PAPER, True)
        for i, (label, color) in enumerate(
            zip(
                ("0", "1–4", "5–9", "10+", "Stop present"),
                (*SHADES, STOPPED),
                strict=True,
            )
        ):
            x = 211 + 84 * i
            self.box(x, 403, 21, 10, color)
            self.text(x + 30, 408, label, 14, PAPER)
        self.text(
            1275,
            408,
            "Shore totals include ramps    ·    Island labels count vehicles on each ramp",
            14,
            TEXT,
            False,
            "e",
        )

    def island(self, west, entry, active, stopped):
        # The island spans 1.12 km. W1 and E5 each have an exit then an entry.
        left = west == entry
        x = 597 if left else 723
        y = 223 if west else 355
        points = [
            (x + (1 if left else -1) * i, y + (-1 if west else 1) * 28 * smooth(i / 50))
            for i in range(51)
        ]
        self.line(points, STOPPED if stopped else CYAN if active else ROAD, 7)
        self.text(
            x + (-7 if left else 7),
            points[-1][1],
            f"{'In' if entry else 'Out'}  {active:,}",
            14,
            TEXT,
            True,
            "e" if left else "w",
        )

    def history(self):
        frames = self.study.frames
        report = self.study.report
        self.box(24, 443, 699, 244, NAVY)
        self.text(44, 468, "Both directions", 18, PAPER, True)
        self.text(
            702,
            468,
            f"Peak   {report['peak_active']:,} active at {clock(report['peak_elapsed'])}",
            16,
            CYAN,
            True,
            "e",
        )
        left, width, base, height = 105, 570, 611, 110
        end = frames[-1]["elapsed"]
        top = max(report["peak_active"], max(total(f, "waiting") for f in frames), 1)
        for v in (0, top // 2, top):
            y = base - height * v / top
            self.text(left - 10, y, f"{v:,}", 13, TEXT, False, "e")
            self.box(left, y, width, 1, DIVIDER)
        for hour in range(0, 25, 4):
            x = left + width * hour * 3600 * 12 / end
            self.text(x, 629, f"{hour:02}:00", 13, TEXT, False, "center")
        for key, color, label, x in (
            ("active", CYAN, "Active on road", 44),
            ("waiting", GOLD, "Waiting", 227),
        ):
            self.line(
                [
                    (
                        left + width * f["elapsed"] / end,
                        base - height * total(f, key) / top,
                    )
                    for f in frames
                ],
                color,
                2,
            )
            self.box(x, 658, 22, 3, color)
            self.text(x + 30, 659, label, 15, PAPER)
        self.box(left + width * self.p.current["elapsed"] / end - 1, 494, 2, 121, PAPER)
        self.text(702, 659, "Waiting = stopped on road + off map", 14, TEXT, False, "e")

    def ledger(self):
        f = self.p.current
        self.box(737, 443, 559, 244, WASH)
        self.text(757, 468, "Trips now", 18, INK, True)
        for x, label in ((1057, "West"), (1165, "East"), (1275, "Total")):
            self.text(x, 468, label, 15, SLATE, True, "e")
        for i, (key, label) in enumerate(
            (
                ("requested", "Requested"),
                ("arrived", "Arrived"),
                ("active", "Active on road"),
                ("offmap", "Off map"),
                ("unfinished", "Unfinished"),
                ("waiting", "Waiting"),
                ("unserved", "Unserved"),
            )
        ):
            y = 497 + i * 23
            if key == "unfinished":
                self.box(748, y - 11, 537, 23, "#d7e8e1")
            self.text(757, y, label, 15, INK, key == "unfinished")
            w, e = (r[key] for r in f["counts"])
            for x, n in ((1057, w), (1165, e), (1275, w + e)):
                self.text(
                    x,
                    y,
                    f"{n:,}",
                    15,
                    RUST if key == "unserved" and n else TEAL,
                    True,
                    "e",
                )
        self.text(
            757,
            663,
            f"Requested so far    ·    {f['cars']:,} cars    +    {f['trucks']:,} trucks",
            15,
            SLATE,
            True,
        )

    def clearance(self):
        r = self.study.report
        final = r["final"]
        midnight = total(r["midnight"], "unfinished")
        left = total(final, "unfinished")
        now = total(self.p.current, "unfinished")
        after = self.p.current["elapsed"] >= 86400 * 12
        self.text(24, 721, "Midnight backlog", 18, INK, True)
        self.text(397, 721, f"{midnight:,}", 20, TEAL, True, "e")
        self.text(
            24,
            754,
            f"{midnight - now:,} cleared since midnight"
            if after
            else "Requests end at 24:00",
            16,
            SLATE,
        )
        self.box(24, 775, 373, 6, WASH)
        if midnight and after:
            self.box(24, 775, 373 * (midnight - now) / midnight, 6, TEAL)
        minutes, remainder = divmod(r["clearance_steps"] or 0, 720)
        status = (
            f"Last exit   +{minutes} min {remainder / 12:.2f} s"
            if r["cleared"]
            else f"Cutoff   ·   {left:,} unfinished"
        )
        self.text(24, 805, status, 17, TEAL if r["cleared"] else RUST, True)
        self.text(
            24,
            839,
            f"Final   ·   {total(final, 'arrived'):,} arrived   ·   {total(final, 'unserved'):,} unserved",
            15,
            SLATE,
        )

    def performance(self):
        self.text(435, 721, "Native cost", 18, INK, True)
        for x, label in ((657, "Wall (s)"), (769, "p95 (ms)"), (882, "Worst (ms)")):
            self.text(x, 721, label, 14, SLATE, True, "e")
        for i, key in enumerate(("one", "two")):
            row = self.study.metrics[key]
            y = 757 + i * 34
            self.text(435, y, ("1 worker", "2 workers")[i], 16, TEAL, True)
            for x, n in (
                (657, row["wall_ms"] / 1000),
                (769, row["p95_ms"]),
                (882, row["worst_ms"]),
            ):
                self.text(x, y, f"{n:,.3f}", 16, INK, True, "e")
        self.text(
            435,
            839,
            "Movement only    ·    p95 and worst per simulated second",
            15,
            SLATE,
        )

    def replay(self):
        r = self.study.report
        proof = self.p.proof
        passed = proof["passed"] if proof else r["passed"]
        self.box(913, 701, 383, 155, NAVY)
        self.text(933, 725, "Replay    /    1 vs 2 workers", 17, PAPER, True)
        if r["cutoff"]:
            status = "Safety cutoff reached"
        elif passed:
            matched = proof["matched"] if proof else r["receipt"]["matched"]
            status = f"{matched:,} steps matched"
        else:
            status = (
                "Check unavailable"
                if proof and proof.get("unavailable")
                else "Replay mismatch"
            )
        self.text(933, 761, status, 19, CYAN if passed else STOPPED, True)
        self.text(
            933,
            795,
            "Evidence rechecked"
            if proof and passed
            else "Check failed"
            if proof
            else "Recorded comparison",
            15,
            TEXT,
        )
        f = r["final"]
        self.text(
            933,
            830,
            f"Day   ·   {f['cars']:,} cars   +   {f['trucks']:,} trucks",
            15,
            PAPER,
            True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        study = Study(args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    root = tk.Tk()
    NativeDayWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
