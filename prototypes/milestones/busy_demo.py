"""Inspect a busy merge across fixed and shifted worker boundaries."""

import argparse
import tkinter as tk

from busy_flow import ORIGINAL
from busy_playback import Playback
from busy_study import Study
from comparison_window import GOLD, WASH, ComparisonWindow
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, TEAL

TABS = (
    "Start",
    "Peak",
    "Reserve",
    "Before",
    "Transfer",
    "Receive",
    "Release",
    "Exit",
    "Final",
)
ROAD_LEFT = 140
ROAD_RIGHT = 781
ROAD_SCALE = (ROAD_RIGHT - ROAD_LEFT) / 650
ZONE_A = "#e1eaf3"
ZONE_B = "#c5e5dc"
NOTES = {
    "start": "Follow gold car 0 from lane 1 into lane 2.",
    "peak": "Compare live loads before the boundary moves.",
    "reserve": "Car 0 reserves source lane 1 and target lane 2.",
    "before": "Car 0 is changing lanes. The boundary is about to move upstream.",
    "transfer": "A moved car 0. B now owns it and both reservations in the shifted run.",
    "receive": "B executes the next step with the same car and reservation.",
    "release": "Car 0 has cleared lane 1 and now holds only lane 2.",
    "exit": "Car 0 has left the road. Its identity remains in the record.",
    "final": "The run is complete. Check replay verifies the saved recording.",
}


def road_x(position):
    return ROAD_LEFT + position * ROAD_SCALE


def worker(index):
    return "—" if index is None or index < 0 else ("A", "B")[index]


def lane_text(mask):
    return " + ".join(str(lane) for lane in (1, 2, 3) if mask & (1 << lane)) or "—"


class BusyWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root, "Busy merge", Study() if study is None else study, Playback, directory
        )

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        step = self.p.step
        data = self.study.payload(step)
        for i, label in enumerate(TABS):
            stop = 0 if label == "Start" else self.study.holds[label.lower()]
            self.button(
                24 + 142 * i,
                80,
                132,
                label,
                lambda stop=stop: self.seek(stop),
                active=step == stop,
            )
        self.text(24, 157, "One road · eastbound →", 19, INK, True)
        self.text(
            24,
            188,
            "Gold = car 0    ·    Letter = owner    ·    Cyan outline = reserved lanes",
            15,
            SLATE,
        )
        self.road(220, step, False, data)
        self.road(430, step, True, data)
        self.text(
            24,
            646,
            NOTES.get(data["phase"], "Follow car 0 and its two-lane reservation."),
            17,
            INK,
            True,
        )
        self.handoff(step)
        self.results(data)
        self.text(24, 845, "←  →  Step once     Space  Play / pause", 15, SLATE, True)
        self.text(791, 845, "Synthetic road · map units", 14, SLATE, False, "e")

    def road(self, top, step, shifted, data):
        boundary = data["boundary"] if shifted else ORIGINAL
        team = self.study.shifted if shifted else self.study.fixed
        self.text(24, top, "Shifted split" if shifted else "Fixed split", 19, INK, True)
        self.text(790, top, f"A → B at {boundary:g}", 16, TEAL, True, "e")
        y = top + 26
        for lane, end in ((1, 650), (2, 650), (3, 350)):
            row_y = y + (lane - 1) * 43
            self.box(24, row_y, 88, 43, NAVY)
            self.text(
                68,
                row_y + 21,
                f"Lane {lane}" if lane < 3 else "Ramp 3",
                14,
                PAPER,
                True,
                "center",
            )
            self.box(
                ROAD_LEFT, row_y, road_x(min(boundary, end)) - ROAD_LEFT, 42, ZONE_A
            )
            if end > boundary:
                self.box(
                    road_x(boundary), row_y, road_x(end) - road_x(boundary), 42, ZONE_B
                )
        self.box(road_x(350) - 2, y + 86, 3, 42, NAVY)
        self.text(road_x(350) + 12, y + 107, "Ramp ends · merge into 2", 14, INK, True)
        self.box(road_x(boundary) - 1, y - 3, 2, 135 if boundary < 350 else 92, NAVY)
        for row in self.study.vehicles(step, shifted=shifted):
            front = road_x(row["x"])
            width = row["length"] * ROAD_SCALE
            center = y + 21 + row["y"] * 43 / 24
            if row["target"] is not None:
                for lane in row["lanes"]:
                    cy = y + 21 + (lane - 1) * 43
                    self.box(front - width - 2, cy - 15, width + 4, 30, TEAL)
                    self.box(front - width, cy - 12, width, 24, CYAN)
            self.box(
                front - width,
                center - 10,
                width,
                20,
                GOLD if row["slot"] == 0 else NAVY,
            )
            receipt = team.frames[step].get(row["slot"])
            self.text(
                front - width / 2,
                center,
                worker(receipt.owner) if receipt else "—",
                12,
                NAVY if row["slot"] == 0 else PAPER,
                True,
                "center",
            )
        a, b = (
            (data["load_a"], data["load_b"])
            if shifted
            else (data["fixed_a"], data["fixed_b"])
        )
        self.text(
            24,
            y + 155,
            f"Active vehicles    A {a}    B {b}     ·     Queued {data['queued']}",
            15,
            SLATE,
            True,
        )

    def handoff(self, step):
        for i, phase in enumerate(("before", "transfer", "receive")):
            stop = self.study.holds[phase]
            xx = 24 + i * 259
            active = stop == step
            self.box(xx, 682, 246, 121, NAVY if active else WASH)
            fg = PAPER if active else INK
            self.text(
                xx + 14,
                707,
                f"{phase.title()} · step {stop}",
                16,
                MINT if active else TEAL,
                True,
            )
            if step < stop:
                self.text(xx + 14, 754, "Awaiting step", 15, fg)
            else:
                row = self.study.payload(stop)
                self.text(
                    xx + 14,
                    746,
                    f"Executor {worker(row['executor'])}   Owner {worker(row['owner'])}",
                    15,
                    fg,
                    True,
                )
                self.text(xx + 14, 779, f"Held lanes {lane_text(row['held'])}", 15, fg)

    def results(self, data):
        self.box(813, 132, 507, 742, WASH)
        self.text(837, 162, "Car 0 · same stable identity", 19, INK, True)
        self.text(837, 195, self.study.focus_id, 13, SLATE)
        for col, title in ((1110, "Fixed"), (1240, "Shifted")):
            self.text(col, 242, title, 16, TEAL, True, "center")
        for i, (label, fixed, shifted) in enumerate(
            (
                (
                    "Executed by",
                    worker(data["fixed_executor"]),
                    worker(data["executor"]),
                ),
                ("Owner at commit", worker(data["fixed_owner"]), worker(data["owner"])),
                ("Held lanes", lane_text(data["fixed_held"]), lane_text(data["held"])),
                ("Source → target", "1 → 2", "1 → 2"),
                ("Boundary", str(ORIGINAL), str(data["boundary"])),
                (
                    "Active load A / B",
                    f"{data['fixed_a']} / {data['fixed_b']}",
                    f"{data['load_a']} / {data['load_b']}",
                ),
            )
        ):
            yy = 281 + i * 39
            self.text(837, yy, label, 15, INK)
            self.text(1110, yy, fixed, 16, INK, True, "center")
            self.text(1240, yy, shifted, 16, INK, True, "center")
        self.box(813, 523, 507, 351, NAVY)
        self.text(
            837,
            551,
            "Window replay" if self.proof is not None else "Both splits vs. one worker",
            18,
            MINT,
            True,
        )
        result = self.proof if self.proof is not None else self.study.result
        status = (
            f"{result['matched']} / {result['total']} records identical"
            if result["passed"]
            else "Replay check failed / unavailable"
        )
        self.text(837, 590, status, 17, PAPER, True)
        self.text(837, 625, "Worst full tick · 12 movement steps", 15, PAPER)
        for i, key in enumerate(("fixed", "shifted")):
            cost = self.study.metrics.get(key)
            value = (
                f"{cost['worst_us'] / 1000:.3f} ms · tick {cost['tick']}"
                if cost
                else "Not measured"
            )
            self.text(837, 663 + i * 34, f"{key.title()}    {value}", 16, PAPER, True)
        self.text(837, 742, "Workers execute ordered phases.", 16, PAPER, True)
        self.text(
            837,
            776,
            f"{self.study.result['ids']} trip IDs · {self.study.result['claims']} two-lane snapshots checked",
            15,
            PAPER,
        )
        self.text(
            837,
            821,
            f"Trips finished    {data['completed']} / {data['requested']} requested",
            16,
            PAPER,
            True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    study = Study()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    BusyWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
