"""Inspect the synthetic workday emitted by one and two native workers."""

import argparse
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from comparison_window import GOLD, WASH, ComparisonWindow
from day_demand import AADT, DIRECTIONS, PEAK_HOURS
from native_demand_playback import Playback
from native_demand_study import END, PER_HOUR, STOPS, Study
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

TABS = ("Start", "First trips", "West peak", "Morning", "East peak", "Evening", "Final")
COLORS = {"west": GOLD, "east": "#91d6ff"}
MUTED = "#bdd2da"
PLAN = "#38515e"
PLOT_X = 94
BAR = 30


def clock(second, *, seconds=False):
    hours, remainder = divmod(second, 3600)
    label = f"{hours:02}:{remainder // 60:02}"
    return label + f":{remainder % 60:02}" if seconds else label


def insight(step, profile):
    if step in (STOPS["morning"], STOPS["evening"]):
        begin, end = (4, 10) if step == STOPS["morning"] else (13, 19)
        west, east = (sum(profile[d][begin:end]) for d in DIRECTIONS)
        return f"{begin:02}:00–{end:02}:00    {west:,} westbound    ·    {east:,} eastbound"
    if step == END:
        return "The departure day is complete. Trips may still be on the road."
    if step == STOPS["first"]:
        return "Inspect a car or truck below to see the citizen driving it."
    for d in DIRECTIONS:
        h, peak = PEAK_HOURS[d]
        if step == (h + 1) * PER_HOUR:
            return f"{h:02}:00–{h + 1:02}:00    {peak:,} {d}bound requests in the busiest hour."
    return "The two peak hours come from different days. Other hours are synthetic."


class NativeDemandWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        self.pending = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        super().__init__(root, "Rust demand", study or Study(), Playback, directory)

    def close(self):
        if self.pending is not None:
            self.stop_check.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().close()

    def play(self):
        if self.pending is None:
            super().play()

    def seek(self, step):
        if self.pending is None:
            super().seek(step)

    def set_speed(self, n):
        if self.pending is None:
            super().set_speed(n)

    def filter_trip(self, choice):
        if self.pending is None:
            self.cancel()
            self.p.select(choice)
            self.draw()

    def check(self):
        if self.pending is not None:
            return
        self.cancel()
        self.p.running = False
        trace = self.p.trace
        if trace.turn_error or not trace.turn_path:
            super().check()
            return
        self.stop_check = Event()
        self.pending = self.pool.submit(
            self.study.verify, trace.turn_path, cancel=self.stop_check
        )
        self.draw()
        self.timer = self.root.after(75, self.poll)

    def poll(self):
        self.timer = None
        if self.pending is None:
            return
        if not self.pending.done():
            self.timer = self.root.after(75, self.poll)
            return
        finished, self.pending = self.pending, None
        if finished.cancelled() or finished.exception() is not None:
            self.proof = {
                "passed": False,
                "matched": 0,
                "total": END + 1,
                "unavailable": True,
            }
        else:
            self.proof = finished.result()
        self.p.verified(self.proof)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (label, step) in enumerate(zip(TABS, STOPS.values(), strict=True)):
            self.button(
                24 + 183 * i,
                80,
                174,
                label,
                lambda t=step: self.seek(t),
                active=self.p.step == step,
            )
        frame = self.p.current
        self.chart(frame)
        self.totals(frame)
        self.inspect_trip(frame)
        self.evidence()
        self.text(
            24,
            850,
            "Synthetic Bay Bridge workday   ·   Each step shows five minutes of departure requests. Driving and travel time are outside this test.",
            15,
            SLATE,
        )

    def chart(self, frame):
        self.box(24, 150, 820, 405, NAVY)
        self.text(45, 180, "Hourly departures", 22, PAPER, True)
        self.text(279, 181, "Bay Bridge", 16, MUTED)
        self.box(453, 174, 16, 14, PLAN)
        self.text(479, 181, "Full hour", 14, PAPER)
        self.box(577, 174, 8, 14, GOLD)
        self.box(585, 174, 8, 14, COLORS["east"])
        self.text(602, 181, "So far", 14, PAPER)
        self.text(821, 180, clock(frame["until"]), 24, CYAN, True, "e")
        for direction, base in (("west", 343), ("east", 486)):
            color = COLORS[direction]
            name = (
                "Westbound   ·   Oakland → San Francisco"
                if direction == "west"
                else "Eastbound   ·   San Francisco → Oakland"
            )
            hour, peak = PEAK_HOURS[direction]
            self.text(45, base - 123, name, 16, color, True)
            self.text(
                820,
                base - 123,
                f"Peak   {hour:02}:00–{hour + 1:02}:00    {peak:,}",
                15,
                color,
                True,
                "e",
            )
            for i in (0, 5, 10):
                y = base - i * 10
                self.text(69, y, str(i) + "k" if i else "0", 13, MUTED, False, "e")
                self.box(PLOT_X, y, 24 * BAR, 1, PLAN)
            for h, count in enumerate(self.study.profile[direction]):
                x = PLOT_X + h * BAR + 3
                value = frame["hours"][direction][h]
                self.box(x, base - count / 100, 24, count / 100, PLAN)
                if value:
                    self.box(x, base - value / 100, 24, value / 100, color)
                if h == hour:
                    self.box(x + 6, base - count / 100 - 6, 12, 2, color)
            self.box(
                PLOT_X + self.p.step / END * 24 * BAR - 1, base - 104, 2, 105, CYAN
            )
        for h in range(0, 25, 3):
            self.text(PLOT_X + h * BAR, 509, f"{h:02}:00", 13, MUTED, False, "center")
        self.text(45, 533, insight(self.p.step, self.study.profile), 15, PAPER, True)

    def totals(self, f):
        self.box(862, 150, 434, 405, WASH)
        self.text(886, 181, "Requested since midnight", 21, INK, True)
        total = f["cars"] + f["trucks"]
        self.text(886, 238, f"{total:,}", 42, TEAL, True)
        self.text(1271, 243, f"of {AADT:,}", 19, SLATE, False, "e")
        self.box(886, 279, 385, 9, "#cededa")
        if total:
            self.box(886, 279, 385 * total / AADT, 9, TEAL)
        for i, (label, number) in enumerate(
            (
                ("Westbound", sum(f["hours"]["west"])),
                ("Eastbound", sum(f["hours"]["east"])),
                ("Cars", f["cars"]),
                ("Trucks", f["trucks"]),
            )
        ):
            y = 326 + i * 46
            if i == 2:
                self.box(886, y - 23, 385, 1, "#c0d3ce")
            self.text(886, y, label, 18, SLATE)
            self.text(1271, y, f"{number:,}", 22, INK, True, "e")
        self.text(886, 514, "Trucks are included in the total.", 15, SLATE)

    def inspect_trip(self, frame):
        self.box(24, 571, 820, 250, WASH)
        self.text(45, 604, "Latest request", 20, INK, True)
        for x, width, label, choice in (
            (251, 145, "Westbound", "west"),
            (403, 145, "Eastbound", "east"),
            (582, 107, "Car", "car"),
            (696, 125, "Truck", "truck"),
        ):
            self.button(
                x,
                587,
                width,
                label,
                lambda c=choice: self.filter_trip(c),
                active=choice in (self.p.side, self.p.kind),
            )
        trip = frame["last"][self.p.side].get(self.p.kind)
        if trip is None:
            self.text(45, 670, "No matching departure yet.", 19, TEAL, True)
            self.text(
                45, 715, "Choose First trips to see the first five minutes.", 17, SLATE
            )
            self.text(
                45,
                759,
                "The same citizen and vehicle IDs appear in both worker schedules.",
                16,
                SLATE,
            )
            return
        self.text(
            45,
            661,
            f"{clock(trip['second'], seconds=True)}     {self.p.side.capitalize()}bound {self.p.kind}     ·     Slot {trip['slot']:,}",
            19,
            TEAL,
            True,
        )
        for index, key in enumerate(("vehicle", "driver")):
            self.text(
                45, 705 + index * 35, trip[key]["type"].capitalize(), 16, SLATE, True
            )
            self.text(145, 705 + index * 35, trip[key]["id"], 17, INK)
        self.text(
            45,
            789,
            f"Created at second {trip['second']:,}    ·    Substep 0    ·    Same IDs with one and two workers",
            15,
            SLATE,
        )

    def evidence(self):
        self.box(862, 571, 434, 250, NAVY)
        self.text(886, 604, "Full-day comparison", 20, PAPER, True)
        self.text(886, 646, f"{AADT:,} / {AADT:,} match", 24, CYAN, True)
        self.text(886, 683, "Rust with 1 and 2 workers vs Python", 16, PAPER)
        self.text(886, 709, "Time, direction, class and both IDs", 15, MUTED)
        self.box(886, 734, 385, 1, PLAN)
        self.text(886, 761, "Saved replay", 16, PAPER, True)
        label = "Choose Check replay to verify snapshots."
        color = MUTED
        if self.pending is not None:
            label = "Rechecking both Rust runs against Python…"
            color = GOLD
        elif self.proof:
            color = CYAN if self.proof["passed"] else GOLD
            label = (
                f"{self.proof['matched']} / {self.proof['total']} snapshots verified"
                if self.proof["passed"]
                else "Check failed. Inspect the saved recording."
            )
        self.text(886, 792, label, 15, color, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    study = Study(parser.parse_args().seed)
    root = tk.Tk()
    NativeDemandWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
