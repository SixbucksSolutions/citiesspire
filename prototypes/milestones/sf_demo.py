"""Inspect the San Francisco connection inventory and two recorded probes."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE
from sf_playback import Playback
from sf_study import Study
from shore_view import description, detail, draw_map
from twoway_demo import proof_detail

STOPS = (
    ("start", "Start"),
    ("entry", "Entry"),
    ("deck", "Deck"),
    ("exit", "Exit"),
    ("street", "Street"),
    ("final", "Final"),
)
CORAL = "#ffab98"


def project(point):
    """Swap whole direction groups; preserve each group's lane and shore order."""
    x, y = point
    offset = 160 if y < 204 else (-160 if y > 204 else 0)
    return 221 + x * 0.405, 290 + y * 0.67 + offset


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

    def line(self, points, color, width, *, arrow=False, dashed=False):
        coordinates = [self.px(v) for point in points for v in project(point)]
        item = self.view.create_line(
            *coordinates,
            fill=color,
            width=self.px(width),
            smooth=False,
            dash=(self.px(7), self.px(5)) if dashed else (),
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
        self.text(900, 211, "BAY BRIDGE", 16, SLATE, True, "e")
        self.box(24, 234, 898, 390, NAVY)
        self.text(44, 253, "SF connections · all 12 movements", 16, PAPER, True)
        self.map(selected)
        self.evidence()
        self.box(24, 642, 898, 210, WASH)
        self.text(44, 665, description(selected), 19, INK, True)
        self.text(44, 694, self.selection_detail(), 16, INK, True)
        self.text(
            44,
            721,
            "Gold car travels east · Blue car travels west · Gold highlights the selected connection",
            15,
            SLATE,
        )
        sample = self.study.sample(self.p.step)
        payload = self.study.payload(self.p.step, self.p.index, self.p.fault)
        self.text(
            44,
            750,
            f"East · {payload['east']} · sections held {payload['east_held']}",
            16,
            INK,
            True,
        )
        self.text(
            470,
            750,
            f"West · {payload['west']} · sections held {payload['west_held']}",
            16,
            INK,
            True,
        )
        self.text(
            44,
            778,
            f"{sample['completed']} of 2 finished · Each car holds both sections until its rear clears the join.",
            15,
            SLATE,
        )
        self.text(
            44,
            800,
            "Ramp counts and geometry are estimates. Street endpoints and through lanes are separate.",
            15,
            SLATE,
        )
        self.text(
            44,
            830,
            "Select a path to pause and inspect it. The two cars keep their assigned routes.",
            15,
            SLATE,
        )

    def map(self, selected):
        draw_map(self, selected, project, oakland=False)

    def selection_detail(self):
        return detail(self.study.connections[self.p.index])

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
