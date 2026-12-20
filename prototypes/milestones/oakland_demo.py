"""Inspect Oakland lane stations, competing traffic and recorded delay."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from oakland_playback import Playback
from oakland_study import Study
from oakland_view import description, detail, draw_map, project
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE
from twoway_demo import proof_detail

STOPS = (
    ("start", "Start"),
    ("bypass", "Bypass"),
    ("entry", "Entry"),
    ("yield", "Yield"),
    ("meter", "Meter"),
    ("merge", "Merge"),
    ("deck", "Deck"),
    ("exit", "Exit"),
    ("plaza", "Plaza"),
    ("final", "Final"),
)
CORAL = "#ffab98"


class OaklandWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "Oakland", study or Study(seed=42), Playback, directory)
        root.title("CitiesSpire · Oakland 2 · Plaza and Maze")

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
            arrowshape=(self.px(5), self.px(7), self.px(2)),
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
                    24 + i * 94,
                    80,
                    86,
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
        for i, connection in enumerate(self.study.connections):
            self.button(
                24 + (i % 8) * 160,
                143 + (i // 8) * 44,
                152,
                connection["label"],
                lambda n=i: self.select(n),
                active=self.p.index == i,
            )
        selected = self.study.connections[self.p.index]
        self.text(24, 247, "BAY BRIDGE", 16, SLATE, True)
        self.text(900, 247, "OAKLAND  /  EASTSHORE & I-580", 16, SLATE, True, "e")
        self.box(24, 269, 898, 365, NAVY)
        self.text(
            44,
            465,
            "Westbound   20 → 16 → 5 lanes      ·      Eastbound   5 → 8 → 6 lanes",
            16,
            PAPER,
            True,
        )
        self.map(selected)
        self.evidence()
        self.box(24, 642, 898, 210, WASH)
        self.text(44, 665, description(selected, self.study.routes), 19, INK, True)
        self.text(44, 694, self.selection_detail(), 16, INK, True)
        self.text(
            44,
            721,
            "Gold travels east · Blue travels west · White outline means yielding",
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
            f"{sample['completed']} of {sample['requested']} finished · Trucks use wider markers · Gold paths show selection",
            15,
            SLATE,
        )
        self.text(
            44,
            804,
            f"Lost steps versus solo · East {sample['delay']['east']} · West {sample['delay']['west']}",
            15,
            SLATE,
        )
        self.text(
            44,
            830,
            {
                "yield": "Driver’s right · Plaza 15 yields to 14 before both enter meter lane 5.",
                "merge": "Second squeeze · Traffic from two meter lanes converges on L_W4.",
                "bypass": "Purple · Follow the far-right bypass to its modeled rejoin at L_W1.",
                "exit": "L_E4 widens · The following car can separate from the slower truck.",
            }.get(
                payload["phase"],
                "Purple · Bypasses · Access rules and metering lights are off",
            ),
            15,
            SLATE,
        )

    def map(self, selected):
        draw_map(self, selected)

    def selection_detail(self):
        return detail(self.study.connections[self.p.index])

    def evidence(self):
        self.box(940, 269, 356, 583, NAVY)
        self.text(960, 294, "CONNECTION COVERAGE", 17, PAPER, True)
        self.text(
            960, 325, "Test copy" if self.p.fault else "Actual graph", 20, GOLD, True
        )
        coverage = self.study.coverage(self.p.fault)
        y = 360
        for key in ("missing", "extra", "illegal"):
            self.text(960, y, f"{key.title()} · {len(coverage[key])}", 17, PAPER, True)
            for issue in coverage[key][:2]:
                y += 26
                self.text(960, y, issue, 13, PAPER)
            y += 39
        self.text(
            960,
            y,
            f"Geometry estimates · {len(coverage['uncertain'])} of 28",
            16,
            PAPER,
            True,
        )
        y += 31
        self.text(960, y, "Test gaps changes a private copy.", 14, PAPER)
        self.text(960, y + 25, "The map keeps the original routes.", 14, PAPER)
        self.text(960, 670, "REPLAY EVIDENCE", 17, PAPER, True)
        result = self.proof if self.proof is not None else self.study.result
        label = "Window recording" if self.proof is not None else "Study comparison"
        self.text(960, 700, label, 16, PAPER)
        self.text(
            960,
            734,
            "MATCH" if result["passed"] else "FAILED",
            22,
            MINT if result["passed"] else CORAL,
            True,
        )
        self.text(960, 764, proof_detail(result), 15, PAPER)
        self.text(960, 800, "Audit faults are separate from replay.", 14, PAPER)
        self.text(960, 826, "Real-world validation pending.", 14, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    OaklandWindow(root, study=Study(seed=args.seed))
    root.mainloop()


if __name__ == "__main__":
    main()
