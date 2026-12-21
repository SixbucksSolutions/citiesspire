"""Follow a recorded Bay Bridge car and truck in the 2D trip inspector."""

import argparse
import tkinter as tk
from functools import partial
from pathlib import Path

from comparison_window import WASH, ComparisonWindow
from native_corridor_map import STOPPED, TEXT
from native_trip_map import draw_map
from native_trip_playback import Playback
from native_trip_reference import BRAKE
from native_trip_study import Study
from replay_demo import CYAN, INK, NAVY, PAPER, RUST
from report_canvas import SLATE, TEAL

LEFT, RIGHT, TOP, BASE = 92, 677, 624, 738
MPH = 12 * 3600 / 1_609_344


def clock(tick):
    hours, rest = divmod(tick, 12 * 3600)
    minutes, rest = divmod(rest, 12 * 60)
    return f"{hours:02}:{minutes:02}:{rest / 12:05.2f}"


def duration(steps):
    minutes, seconds = divmod(steps, 720)
    return f"{minutes}m {seconds / 12:05.2f}s"


def explanation(frame):
    reason = frame["reason"]
    if reason == "offmap":
        return "The request is waiting for admission."
    if reason == "exit":
        return "The rear has cleared the destination."
    if reason == "reserved":
        return "The exit is reserved. Hold cruising speed."
    old, new = frame["before"][3], frame["after"][3]
    room = frame["limit_mm"] - frame["before"][2]
    # Mirror the following thresholds used by gateway-day-v1. The 2 m
    # minimum bumper clearance is already subtracted from travel room.
    if frame["following"]:
        if old == 0 and room < 2000:
            return "Wait for 2 m of travel room before restarting."
        if new < old <= 200 and room < 800:
            return "Slow queue. Brake with less than 0.8 m of travel room."
    if old > new > 0:
        # Explain the observed decision without choosing a new speed.
        # The first term is a step at unchanged speed, then maximum braking.
        need = sum(range(old, 0, -BRAKE))
        if need > room:
            return f"Keeping speed needs {need / 1000:.3f} m to stop. Only {room / 1000:.3f} m available."
    if reason == "seam":
        return "The next link has not granted entry."
    if reason == "crossing":
        return "Keep 2 m behind the last vehicle through the junction."
    if reason == "terminal":
        return "Approach the exit meter until it clears."
    if reason == "receiver":
        return "Entry granted. Check room on the next link."
    if frame["after"][3] == 0:
        return "Hold the gap until the queue opens up."
    return "Allow 2 m behind the vehicle ahead."


def profile(trip):
    """Keep both speed extrema in each column, in time order."""
    n = len(trip.frames)
    width = RIGHT - LEFT
    points = []
    for col in range(width):
        velocities = [
            (f["after"][3], i)
            for i, f in enumerate(
                trip.frames[col * n // width : (col + 1) * n // width]
            )
            if f["after"] is not None
        ]
        if velocities:
            for v, _ in sorted((min(velocities), max(velocities)), key=lambda e: e[1]):
                points.extend((LEFT + col, BASE - (BASE - TOP) * v * MPH / 40))
    return points


class NativeTripWindow(ComparisonWindow):
    def __init__(self, root, study, *, directory=None):
        self.profiles = {t.side: profile(t) for t in study.trips}
        super().__init__(root, "Trip lab", study, Playback, directory)

    def position_label(self):
        f = self.p.current
        return f"{clock(f['tick'] + (f['event'] == 'exit'))}   ·   {f['tick']:,}"

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        if LEFT <= x <= RIGHT and TOP <= y <= BASE:
            trip, index = self.study.select(self.p.step)
            pos = round((x - LEFT) / (RIGHT - LEFT) * (len(trip.frames) - 1))
            return partial(self.seek, self.p.step - index + pos)
        return super().target(event)

    def check(self):
        self.cancel()
        self.p.verify()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        trip, index = self.study.select(self.p.step)
        for i, t in enumerate(self.study.trips):
            self.button(
                24 + 142 * i,
                80,
                134,
                t.side.capitalize() + "bound",
                partial(self.seek, self.study.starts[i]),
                active=t is trip,
                dark=True,
            )
        start = self.p.step - index
        for i, (label, k) in enumerate(trip.holds.items()):
            self.button(
                328 + i * 139,
                80,
                132,
                label,
                partial(self.seek, start + k),
                active=index == k,
            )
        draw_map(self, trip, index)
        self.history(trip, index)
        self.decision(trip, index)
        self.replay()

    def history(self, trip, index):
        stats = trip.stats
        self.box(24, 511, 680, 345, WASH)
        self.text(
            44,
            540,
            f"{stats['class'].title()}  {stats['slot']:,}    /    Route {stats['route']}",
            20,
            INK,
            True,
        )
        self.text(
            680,
            540,
            f"{clock(stats['request_tick'])}   →   {clock(stats['exit_tick'] + 1)}",
            16,
            SLATE,
            True,
            "e",
        )
        self.text(44, 576, "Speed   ·   mph", 16, TEAL, True)
        self.text(
            680,
            576,
            "Click the chart to seek    ·    ← / →  one step",
            15,
            SLATE,
            False,
            "e",
        )

        # The horizontal axis is elapsed trip time even for westbound travel.
        def x(i):
            return LEFT + (RIGHT - LEFT) * i / (len(trip.frames) - 1)

        a, b = x(trip.holds["On deck"]), x(trip.holds["Exit road"])
        self.box(a, TOP, b - a, BASE - TOP, "#d2e8e2")
        for value in (0, 20, 40):
            y = BASE - (BASE - TOP) * value / 40
            self.text(71, y, str(value), 13, SLATE, False, "e")
            self.box(LEFT, y, RIGHT - LEFT, 1, "#b3cfca")
        self.text((a + b) / 2, 607, "Deck", 13, TEAL, True, "center")
        self.view.create_line(
            *(self.px(v) for v in self.profiles[trip.side]),
            fill=TEAL,
            width=max(1, self.px(2)),
        )
        self.box(x(index) - 1, TOP - 6, 2, BASE - TOP + 12, RUST)
        self.text(LEFT, 761, "Request", 14, SLATE)
        self.text(RIGHT, 761, "Arrived", 14, SLATE, False, "e")
        for pos, title, value in (
            (44, "Trip time", duration(stats["travel_steps"])),
            (265, "Stopped on road", duration(stats["stopped_steps"])),
            (506, "Braking steps", f"{stats['brake_steps']:,}"),
        ):
            self.text(pos, 795, title, 15, SLATE)
            self.text(pos, 826, value, 20, INK, True)

    def decision(self, trip, index):
        f = trip.frames[index]
        before, after = f["before"], f["after"]
        if not after:
            state = "Arrived" if before else "Requested"
            speed = "Off the road"
        else:
            v, w = before[3], after[3]
            state = (
                "Stopped"
                if w == 0
                else "Braking"
                if w < v
                else "Accelerating"
                if w > v
                else "Steady"
            )
            speed = f"{v * MPH:.2f}   →   {w * MPH:.2f} mph"
        self.box(718, 511, 578, 161, WASH)
        self.text(
            738, 540, state, 20, RUST if state in ("Braking", "Stopped") else TEAL, True
        )
        self.text(1276, 540, speed, 18, INK, True, "e")
        self.text(738, 578, explanation(f), 17, INK)
        self.text(
            738,
            613,
            f"Trip step {index + 1:,} of {len(trip.frames):,}    ·    0 lane changes    ·    0 detours",
            15,
            SLATE,
        )
        self.text(738, 646, trip.stats["vehicle"], 15, SLATE)

    def replay(self):
        self.box(718, 686, 578, 170, NAVY)
        self.text(738, 713, "Headless and 2D    /    1 and 2 workers", 17, PAPER, True)
        proof = self.p.proof
        ok = not proof or proof["verified"]
        self.text(
            1276,
            713,
            ("Rechecked" if proof else "Matched") if ok else "Check failed",
            16,
            CYAN if ok else STOPPED,
            True,
            "e",
        )
        report = self.study.report
        self.text(
            738,
            752,
            f"{report['steps']:,} day movements   ·   {self.study.end + 1:,} tagged steps"
            if ok
            else "Evidence unavailable or changed. Reopen after checking files.",
            16,
            CYAN if ok else STOPPED,
            True,
        )
        self.text(
            738,
            789,
            f"231,000 arrived    ·    Last exit  +{duration(report['clearance_steps'])}",
            16,
            PAPER,
        )
        cost = self.study.metrics["two"]
        self.text(
            738,
            827,
            f"2 workers   ·   Motion only   ·   p95 {cost['p95_ms']:.3f} ms   ·   Worst {cost['worst_ms']:.3f} ms",
            15,
            TEXT,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case", type=Path, help="Audited --follow-day result with headless.json"
    )
    args = parser.parse_args()
    try:
        study = Study(args.case)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    root = tk.Tk()
    NativeTripWindow(root, study)
    root.mainloop()


if __name__ == "__main__":
    main()
