"""Follow the truck using the six recordings produced by traffic-case."""

import argparse
import tkinter as tk
from functools import partial

from comparison_window import GOLD, WASH, ComparisonWindow
from native_commute_playback import Playback
from native_commute_study import AFTER, MODES, Study
from native_corridor_map import CAR, STOPPED, TEXT, TRUCK, draw
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

LABELS = ("1 worker", "2 workers", "1 → 2", "2 → 1")


def workers(n):
    return "1 worker" if n == 1 else "2 workers"


def insight(data):
    first, last = MODES[data["mode"]]
    if first != last:
        saved = f"Saved with {workers(first)}. The truck has four claims across two lanes and two sections."
        resumed = f"A fresh Rust process resumed with {workers(last)}. All four claims survived."
    else:
        saved = "At the save boundary the truck holds both lanes across two sections."
        resumed = "Uninterrupted at the first step after the save. The truck still has four claims."
    return {
        "start": "Truck 101 leaves Oakland in W4. It needs W3 to reach Fremont.",
        "mid_change": "The truck starts moving from W4 to W3 on the westbound deck.",
        "save": saved,
        "resume": resumed,
        "clear_w4": "The rear has cleared W4. Only W3 is reserved now.",
        "queue": "The Oakland pocket is full. Three vehicles are stopped on the eastbound deck.",
        "truck_exit": "Truck 101 has cleared Fremont. The Oakland queue remains.",
        "release": "The Oakland gate opens at step 980. The remaining six trips can drain.",
        "final": "All 26 trips finished. Both worker switches reproduced the uninterrupted crossing.",
    }.get(data["phase"], "Each vehicle is drawn from a committed Rust movement record.")


def duration(ns):
    return f"{ns / 1e6:,.1f}"


def lane_names(row):
    if row["direction"] == "west":
        return " → ".join(f"W{lane}" for lane in row["lanes"])
    # Car 0 uses the Essex approach's local numbering, shown on E2 and E3.
    return " → ".join("Essex" if lane == 3 else f"E{lane + 1}" for lane in row["lanes"])


class NativeCommuteWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        super().__init__(root, "Rust commute", study, Playback, directory)

    def focus(self, slot):
        self.cancel()
        self.p.focus(slot)
        self.draw()

    def switch(self, mode):
        self.cancel()
        self.p.switch(mode)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        for i, (label, step) in enumerate(s.holds.items()):
            self.button(
                24 + i * 142,
                80,
                132,
                label,
                partial(self.seek, step),
                active=step == self.p.step,
            )
        for i, (mode, label) in enumerate(zip(MODES, LABELS, strict=True)):
            self.button(
                24 + i * 117,
                139,
                108,
                label,
                partial(self.switch, mode),
                active=s.mode == mode,
            )
        for i, (label, slot) in enumerate((("Truck 101", 101), ("Car 0", 0))):
            self.button(
                508 + i * 120,
                139,
                112,
                label,
                partial(self.focus, slot),
                active=s.slot == slot,
            )
        for x, col, label in (
            (770, GOLD, "Selected"),
            (883, CAR, "Car"),
            (950, TRUCK, "Truck"),
            (1036, STOPPED, "Stopped"),
            (1145, CYAN, "Lane change"),
        ):
            self.box(x, 149, 21, 16, NAVY)
            self.box(x + 3, 152, 15, 10, col)
            self.text(x + 28, 157, label, 14, INK, True)
        f = self.p.current
        draw(self, f)
        data = self.p.payload()["native_commute"]
        self.text(24, 603, insight(data), 17, INK, True)
        self.text(1296, 603, f"{data['completed']} / 26 finished", 17, TEAL, True, "e")
        self.trip(f)
        self.costs()
        self.footer()

    def trip(self, f):
        s = self.study
        first, last = MODES[s.mode]
        w = first if self.p.step <= AFTER else last
        stage = (
            "Uninterrupted"
            if first == last
            else ("Before restart" if self.p.step <= AFTER else "After restart")
        )
        self.box(24, 629, 610, 179, WASH)
        self.text(
            43,
            655,
            "Truck 101   ·   Meter 11 → Fremont"
            if s.slot == 101
            else "Car 0   ·   Essex → Oakland E3",
            17,
            TEAL,
            True,
        )
        self.text(614, 655, workers(w), 16, INK, True, "e")
        row = next((v for v in f["vehicles"] if v["slot"] == s.slot), None)
        if row:
            lanes = lane_names(row)
            status = f"{lanes}    ·    {len(row['held'])} held    ·    {row['speed']:.2f} units/step"
        elif self.p.step < s.trips[s.slot]["arrival"]:
            status = f"Scheduled at {s.trips[s.slot]['arrival']}"
        else:
            status = (
                f"Exited at {s.results[s.slot]['exit_step']:,}    ·    No claims left"
            )
        self.text(43, 690, stage, 15, SLATE, True)
        self.text(614, 690, status, 15, SLATE, True, "e")
        trip = s.trips[s.slot]
        for k, tag in enumerate((trip["id"], trip["driver"]["id"])):
            self.text(43, 727 + 32 * k, tag, 15, INK)
        self.text(
            43,
            789,
            "1 → 2 and 2 → 1 change worker count between steps 418 and 419.",
            14,
            TEAL,
        )

    def costs(self):
        s = self.study
        host = s.report["host"]
        self.box(646, 629, 650, 179, NAVY)
        self.text(665, 654, "Headless Rust", 17, PAPER, True)
        self.text(
            1276,
            654,
            f"{host['os'][:10].title()}   ·   {(host['cpu'] or host['arch'])[:39]}",
            14,
            TEXT,
            False,
            "e",
        )
        cols = (938, 1047, 1150, 1276)
        for x, title in zip(
            cols, ("Native ms", "Output ms", "Wall ms", "Peak MiB"), strict=True
        ):
            self.text(x, 684, title, 14, TEXT, False, "e")
        for i, (key, label) in enumerate((("one", "1 worker"), ("pair", "2 workers"))):
            m = s.metrics[key]
            self.text(665, 715 + 28 * i, label, 16, PAPER, True)
            peak = m["peak_kib"]
            stats = (
                duration(m["native_ns"]),
                duration(m["output_ns"]),
                duration(m["process_ns"]),
                f"{peak / 1024:.2f}" if peak else "n/a",
            )
            for x, value in zip(cols, stats, strict=True):
                self.text(x, 715 + 28 * i, value, 16, CYAN, True, "e")
        self.text(
            665,
            781,
            "Full runs   ·   Wall includes launch and output   ·   One sample per schedule",
            14,
            TEXT,
        )

    def footer(self):
        result = self.proof
        if result is None:
            msg = "Rust matched 1,135 steps and both saves. Check replay compares this viewer’s recording."
        elif result["passed"]:
            msg = "Verified   ·   All 1,135 viewer records match Rust. Both saves and both restarts checked."
        else:
            msg = "Check failed   ·   Recording or native evidence missing or changed."
        self.text(
            24,
            839,
            msg,
            16,
            TEAL if result is None or result["passed"] else "#9b321c",
            True,
        )
        self.text(
            1296, 839, "Estimated map   ·   Synthetic trips", 14, SLATE, False, "e"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="Directory created by --commute-check")
    args = parser.parse_args()
    try:
        study = Study(args.directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    root = tk.Tk()
    NativeCommuteWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
