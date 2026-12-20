"""Inspect the San Francisco connection inventory and two recorded probes."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE
from sf_playback import Playback
from sf_study import Study
from twoway_demo import proof_detail

STOPS = (
    ("start", "Start"),
    ("entry", "Entry"),
    ("deck", "Deck"),
    ("exit", "Exit"),
    ("street", "Street"),
    ("final", "Final"),
)
BLUE = "#a9dfff"
CORAL = "#ffab98"
ROAD = "#294756"


def project(point):
    """Keep SF on the left and preserve the engine's schematic alignment."""
    return 112 + point[0] * 0.59, 280 + point[1] * 0.70


class SFWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "SF ramps", study or Study(seed=42), Playback, directory)

    def select(self, index):
        self.cancel()
        self.p.select(index)
        self.draw()

    def audit(self, fault):
        self.cancel()
        self.p.audit(fault)
        self.draw()

    def line(self, points, color, width, *, arrow=False):
        coordinates = [self.px(v) for point in points for v in project(point)]
        item = self.view.create_line(
            *coordinates,
            fill=color,
            width=self.px(width),
            smooth=False,
            arrowshape=(self.px(12), self.px(15), self.px(5)),
        )
        if arrow:
            self.view.itemconfigure(item, arrow="last")

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (key, label) in enumerate(STOPS):
            at = 0 if key == "start" else self.study.holds.get(key)
            if at is not None:
                self.button(
                    24 + i * 116,
                    80,
                    106,
                    label,
                    lambda t=at: self.seek(t),
                    active=self.p.step == at,
                )
        self.button(
            966, 80, 150, "Test gaps", lambda: self.audit(True), active=self.p.fault
        )
        self.button(
            1130, 80, 166, "Restore", lambda: self.audit(False), active=not self.p.fault
        )
        widths = [144, 144] + [82] * 10
        for i, connection in enumerate(self.study.connections):
            x = 24 + sum(width + 8 for width in widths[:i])
            self.button(
                x,
                146,
                widths[i],
                connection["label"],
                lambda n=i: self.select(n),
                active=self.p.index == i,
            )
        selected = self.study.connections[self.p.index]
        self.text(24, 211, "SAN FRANCISCO", 16, SLATE, True)
        self.text(900, 211, "BRIDGE DECK", 16, SLATE, True, "e")
        self.box(24, 234, 898, 390, NAVY)
        self.text(44, 253, "SF connections · all 12 movements", 16, PAPER, True)
        self.map(selected)
        self.evidence()
        self.box(24, 642, 898, 210, WASH)
        self.text(
            44,
            670,
            f"Selected · {selected['label']} · {selected['direction']}bound",
            22,
            INK,
            True,
        )
        self.text(
            44,
            706,
            "The gold line marks the selected path. The gold car heads east and the blue car heads west.",
            16,
            SLATE,
        )
        sample = self.study.sample(self.p.step)
        payload = self.study.payload(self.p.step, self.p.index, self.p.fault)
        self.text(
            44,
            738,
            f"East · {payload['east']} · sections held {payload['east_held']}",
            16,
            INK,
            True,
        )
        self.text(
            470,
            738,
            f"West · {payload['west']} · sections held {payload['west_held']}",
            16,
            INK,
            True,
        )
        self.text(
            44,
            770,
            f"{sample['completed']} of 2 finished · Each car holds both sections until its rear clears the join.",
            15,
            SLATE,
        )
        self.text(
            44,
            800,
            "Ramp counts and geometry are estimates. Each probe travels alone on its path.",
            15,
            SLATE,
        )
        self.text(
            44,
            830,
            "Space plays / pauses · arrows step · selection pauses this same run",
            15,
            SLATE,
        )

    def map(self, selected):
        for connection in self.study.connections:
            if connection["index"] < 2:
                continue
            self.line(connection["points"], ROAD, 11)
            self.line(connection["points"], "#779ba8", 2, arrow=True)
        for connection in self.study.connections[:2]:
            self.line(connection["points"], NAVY, 17)
            self.line(connection["points"], ROAD, 11)
            self.line(connection["points"], MINT, 3, arrow=True)
        self.line(selected["points"], GOLD, 5, arrow=True)
        for lane in range(1, 6):
            for direction, base in (("E", 72), ("W", 240)):
                # The lane pitch is tighter than the scaled Segoe UI line box.
                # Give labels their own spacing without moving the road.
                edge, lane_y = project((0, base + (lane - 1) * 24))
                _, center = project((0, base + 48))
                label_y = center + (lane - 3) * 23
                self.view.create_line(
                    self.px(91),
                    self.px(label_y),
                    self.px(edge - 3),
                    self.px(lane_y),
                    fill=BLUE,
                    width=max(1, self.px(1)),
                )
                self.text(
                    65, label_y, f"L_{direction}{lane}", 13, PAPER, True, "center"
                )
        x, _ = project((380, 0))
        for y in range(311, 537, 9):
            self.box(x - 1, y, 2, 4, PAPER)
        self.text(x + 12, 306, "Deck edge · east →", 13, PAPER)
        self.text(x + 12, 424, "← West · city exit", 13, PAPER)
        self.text(430, 273, "Essex St entry → L_E3", 14, PAPER, True)
        self.text(126, 604, "← Fremont/Folsom exit from L_W3", 14, PAPER, True)
        for row in self.study.sample(self.p.step)["vehicles"]:
            color = GOLD if row["direction"] == "east" else BLUE
            self.line([row["rear"], row["front"]], NAVY, 14)
            self.line([row["rear"], row["front"]], color, 9)
            cx, cy = project(row["front"])
            self.view.create_oval(
                self.px(cx - 5),
                self.px(cy - 5),
                self.px(cx + 5),
                self.px(cy + 5),
                fill=color,
                outline=NAVY,
                width=max(1, self.px(2)),
            )

    def evidence(self):
        self.box(940, 198, 356, 654, NAVY)
        self.text(960, 225, "CONNECTION COVERAGE", 17, PAPER, True)
        self.text(
            960, 257, "Test copy" if self.p.fault else "Actual graph", 20, GOLD, True
        )
        coverage = self.study.coverage(self.p.fault)
        y = 294
        for key in ("missing", "extra", "illegal"):
            self.text(960, y, f"{key.title()} · {len(coverage[key])}", 17, PAPER, True)
            for issue in coverage[key][:2]:
                y += 26
                self.text(960, y, issue, 14, PAPER)
            y += 39
        self.text(
            960,
            y,
            f"Geometry estimates · {len(coverage['uncertain'])} of 12",
            16,
            PAPER,
            True,
        )
        y += 31
        self.text(960, y, "Test gaps changes a private copy.", 14, PAPER)
        self.text(960, y + 25, "The map keeps the original routes.", 14, PAPER)
        self.text(960, 638, "REPLAY EVIDENCE", 17, PAPER, True)
        result = self.proof if self.proof is not None else self.study.result
        label = "Window recording" if self.proof is not None else "Study comparison"
        self.text(960, 674, label, 16, PAPER)
        self.text(
            960,
            708,
            "MATCH" if result["passed"] else "FAILED",
            22,
            MINT if result["passed"] else CORAL,
            True,
        )
        self.text(960, 744, proof_detail(result), 15, PAPER)
        self.text(960, 790, "Audit faults are separate from replay.", 14, PAPER)
        self.text(960, 826, "Real-world validation pending.", 14, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    SFWindow(root, study=Study(seed=args.seed))
    root.mainloop()


if __name__ == "__main__":
    main()
