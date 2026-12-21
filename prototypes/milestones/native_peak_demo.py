"""Inspect recorded Bay Bridge morning traffic and measured native costs."""

import argparse
import tkinter as tk
from functools import partial
from pathlib import Path

from comparison_window import GOLD, WASH, ComparisonWindow
from native_corridor_map import CAR, DIVIDER, ROAD, STOPPED, TEXT, TRUCK, smooth
from native_peak_playback import Playback
from native_peak_study import Study
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

LEFT, RIGHT = 173, 1200
RUST = "#a54525"


def clock(second):
    return f"{second // 3600:02}:{second // 60 % 60:02}"


def track(x, lane):
    # Each route ends at its own zero. Fan the lanes apart at the schematic split.
    spread = smooth((780 - x) / 400)
    return (
        266 + (lane - 3) * 21 + (-14 if lane < 3 else 7 if lane == 3 else 26) * spread
    )


class NativePeakWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "Peak lab", study, Playback, directory)

    def position_label(self):
        return f"{clock(self.p.current['second'])}   /   {clock(self.study.frames[-1]['second'])}"

    def select(self, percent):
        self.cancel()
        self.p.select(percent)
        self.draw()

    def check(self):
        self.cancel()
        self.p.verify()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, percent in enumerate((25, 50, 100)):
            self.button(
                24 + 88 * i,
                80,
                80,
                f"{percent}%",
                partial(self.select, percent),
                active=percent == self.study.percent,
            )
        for i, (label, step) in enumerate(self.study.holds.items()):
            self.button(
                310 + 136 * i,
                80,
                128,
                label,
                partial(self.seek, step),
                active=self.p.step == step,
            )
        self.text(1296, 98, "← / →   Move one minute", 15, SLATE, True, "e")
        self.exit_map()
        self.history()
        self.ledger()
        self.performance()
        self.replay()

    def line(self, points, color, width):
        self.view.create_line(
            *(self.px(v) for point in points for v in point),
            fill=color,
            width=max(1, self.px(width)),
        )

    def exit_map(self):
        f = self.p.current
        self.box(24, 146, 1272, 250, NAVY)
        self.text(
            44, 171, "←  San Francisco    /    Last 300 m westbound", 19, PAPER, True
        )
        self.text(
            1274,
            171,
            f"{f['micro'][0]['exit_queue']:,} stopped over 3.09 km    ·    {sum(v[3] == 0 for v in f['exit'])} in view",
            17,
            STOPPED,
            True,
            "e",
        )
        for lane in range(1, 6):
            self.line(
                [(x, track(x, lane)) for x in range(LEFT - 45, RIGHT + 50, 4)], ROAD, 17
            )
            self.text(
                118,
                track(LEFT, lane),
                "Fremont" if lane == 3 else f"I-80 W{lane}",
                14,
                TEXT,
                True,
                "e",
            )
            self.text(1260, track(RIGHT, lane), f"W{lane}", 14, TEXT, True)
        for distance in (0, 100, 200, 300):
            x = LEFT + distance * (RIGHT - LEFT) / 300
            self.box(x - 1, 193, 2, 154, CYAN if distance == 0 else DIVIDER)
            self.text(x, 362, f"{distance} m", 13, TEXT, False, "center")
        for _, lane, remaining, speed, truck in f["exit"]:
            front = LEFT + remaining * (RIGHT - LEFT) / 300_000
            rear = front + (12 if truck else 4.5) * (RIGHT - LEFT) / 300
            self.line(
                [(front, track(front, lane)), (rear, track(rear, lane))],
                STOPPED if speed == 0 else TRUCK if truck else CAR,
                10,
            )
        for x, label, color in (
            (44, "Exit", CYAN),
            (140, "Moving car", CAR),
            (287, "Moving truck", TRUCK),
            (451, "Stopped", STOPPED),
        ):
            self.box(x, 377, 17, 8, color)
            self.text(x + 25, 381, label, 14, PAPER)
        self.text(
            1274,
            381,
            "Minute sample    ·    Fixed lanes    ·    Schematic split",
            14,
            TEXT,
            False,
            "e",
        )

    def history(self):
        frames = self.study.frames
        self.box(24, 410, 638, 270, NAVY)
        self.text(44, 434, "Requests per 5 minutes", 17, PAPER, True)
        self.text(44, 551, "Waiting westbound", 17, PAPER, True)
        for y, names in ((434, ("West", "East")), (551, ("Microscopic", "FIFO"))):
            for x, label, color in zip((405, 555), names, (CYAN, GOLD), strict=True):
                self.box(x, y - 1, 18, 3, color)
                self.text(x + 26, y, label, 14, PAPER)
        left, width = 105, 527
        for base, binned, series in (
            (
                522,
                True,
                [
                    [
                        frames[i]["micro"][d]["requested"]
                        - frames[i - 5]["micro"][d]["requested"]
                        for i in range(5, len(frames), 5)
                    ]
                    for d in (0, 1)
                ],
            ),
            (
                640,
                False,
                [[f[k][0]["waiting"] for f in frames] for k in ("micro", "fifo")],
            ),
        ):
            top = max(max(s) for s in series) or 1
            for value, y in ((top, base - 64), (0, base)):
                self.box(left, y, width, 1, DIVIDER)
                self.text(left - 10, y, f"{value:,}", 13, TEXT, False, "e")
            for values, color in zip(series, (CYAN, GOLD), strict=True):
                if binned:
                    points = [
                        (left + width * j / len(values), base - 64 * v / top)
                        for i, v in enumerate(values)
                        for j in (i, i + 1)
                    ]
                else:
                    points = [
                        (left + width * i / self.p.end, base - 64 * v / top)
                        for i, v in enumerate(values)
                    ]
                self.line(points, color, 2)
            self.box(
                left + width * self.p.step / self.p.end - 1, base - 70, 2, 75, PAPER
            )
        for i in range(0, len(frames), 60):
            self.text(
                left + width * i / self.p.end,
                660,
                clock(frames[i]["second"]),
                13,
                TEXT,
                False,
                "center",
            )

    def ledger(self):
        f = self.p.current
        self.box(676, 410, 620, 270, WASH)
        self.text(696, 434, f"Trip counts at {clock(f['second'])}", 18, INK, True)
        for x, name in ((941, "West"), (1164, "East")):
            self.text(x, 432, name, 16, SLATE, True, "center")
        columns = (
            (925, "Micro", TEAL),
            (1026, "FIFO", RUST),
            (1149, "Micro", TEAL),
            (1250, "FIFO", RUST),
        )
        for x, label, color in columns:
            self.text(x, 459, label, 14, color, True, "e")
        rows = (
            ("Requested", "requested"),
            ("Arrived", "arrived"),
            ("Active on road", "active"),
            ("Off map", "offmap"),
            ("Unfinished", "unfinished"),
            ("Waiting", "waiting"),
            ("Exit queue", "exit_queue"),
        )
        for i, (label, field) in enumerate(rows):
            y = 482 + 23 * i
            if field == "unfinished":
                self.box(690, y - 11, 585, 23, "#d7e8e1")
            self.text(696, y, label, 15, INK, field == "unfinished")
            for (x, _, color), row in zip(
                columns,
                (f["micro"][0], f["fifo"][0], f["micro"][1], f["fifo"][1]),
                strict=True,
            ):
                self.text(x, y, f"{row[field]:,}", 15, color, True, "e")
        self.text(
            696,
            657,
            "Unfinished = active + off map. Waiting includes off-map trips.",
            14,
            SLATE,
        )

    def performance(self):
        self.text(24, 706, "Native timing", 18, INK, True)
        for x, label in (
            (267, "Wall"),
            (387, "West"),
            (507, "East"),
            (616, "p95"),
            (721, "Worst"),
        ):
            self.text(x, 706, label, 14, SLATE, True, "e")
        self.text(747, 706, "Slowest stage", 14, SLATE, True)
        for i, key in enumerate(("one", "two")):
            m = self.study.metrics[key]
            y = 739 + 30 * i
            self.text(24, y, ("1 worker", "2 workers")[i], 16, TEAL, True)
            for x, field in (
                (267, "wall_ms"),
                (387, "west_ms"),
                (507, "east_ms"),
                (616, "p95_ms"),
                (721, "worst_ms"),
            ):
                self.text(
                    x,
                    y,
                    f"{m[field]:,.3f}"
                    if field in ("p95_ms", "worst_ms")
                    else f"{m[field]:,.0f}",
                    15,
                    INK,
                    True,
                    "e",
                )
            self.text(747, y, m["slowest"], 15, SLATE)
        self.text(
            24,
            800,
            "Movement only, ms    ·    p95 and worst per simulated second    ·    Two workers overlap west and east",
            14,
            SLATE,
        )

    def replay(self):
        proof = self.p.proof
        self.box(912, 696, 384, 118, NAVY)
        self.text(
            931, 718, "Microscopic replay    /    1 vs 2 workers", 16, PAPER, True
        )
        if proof and not proof["passed"]:
            status = (
                "Check unavailable" if proof.get("unavailable") else "Replay mismatch"
            )
            self.text(931, 752, status, 19, STOPPED, True)
        else:
            count = proof["matched"] if proof else self.p.end * 60 * 12
            self.text(931, 752, f"{count:,} movement steps matched", 18, CYAN, True)
        self.text(
            931,
            789,
            "Recording unavailable"
            if proof and not proof["passed"]
            else "Stored evidence rechecked"
            if proof
            else "Recorded comparison",
            14,
            TEXT,
        )
        self.box(24, 827, 1272, 1, WASH)
        self.text(
            24,
            849,
            "Lead-in 03:00–04:00 included    ·    Micro counts stopped vehicles. FIFO counts service waits. Peak queue selects the busiest west exit minute.",
            15,
            SLATE,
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
    NativePeakWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
