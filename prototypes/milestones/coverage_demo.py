"""Follow one of the bounded lane probes and inspect its exact route evidence."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from coverage_map import destinations, draw_map, label
from coverage_network import name
from coverage_playback import Playback
from coverage_study import Study
from coverage_telemetry import PRESET_LABELS, STOPS
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

WARN = "#882b1a"


class CoverageWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root,
            "Path audit",
            study if study is not None else Study(),
            Playback,
            directory,
        )

    def select(self, index):
        self.cancel()
        self.p.select(index)
        self.draw()

    def inspect(self, *, fault=None, matrix=None):
        self.cancel()
        self.p.inspect(fault=fault, matrix=matrix)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        for i, (key, title) in enumerate(PRESET_LABELS.items()):
            index = s.presets[key]
            self.button(
                24 + 150 * i,
                80,
                142,
                title,
                lambda at=index: self.select(at),
                active=index == s.index,
            )
        self.button(
            959, 80, 158, "Test gaps", lambda: self.inspect(fault=True), active=s.fault
        )
        self.button(
            1129,
            80,
            167,
            "Restore",
            lambda: self.inspect(fault=False),
            active=not s.fault,
        )
        for i, (key, at) in enumerate({"start": 0, **s.holds}.items()):
            self.button(
                24 + i * 117,
                143,
                108,
                STOPS[key],
                lambda at=at: self.seek(at),
                active=self.p.step == at,
            )
        for delta, x, title in ((-1, 849, "Prev path"), (1, 979, "Next path")):
            index = (s.index + delta) % len(s.probes)
            self.button(x, 143, 121, title, lambda at=index: self.select(at))
        self.button(
            1110,
            143,
            186,
            "Show map" if self.p.matrix else "Destinations",
            lambda: self.inspect(matrix=not self.p.matrix),
            active=self.p.matrix,
        )
        if self.p.matrix:
            destinations(self, s)
        else:
            draw_map(self, s, self.p.step)
        self.journey()
        self.evidence()

    def journey(self):
        s = self.study
        p = s.focus
        i = self.p.step
        self.box(24, 575, 920, 274, WASH)
        self.text(44, 603, f"{name(s.path[0])}  →  {name(s.path[-1])}", 21, INK, True)
        self.text(
            922,
            603,
            f"Path {s.index + 1} / {len(s.probes)}    ·    {p.sections[0].direction.title()}bound",
            16,
            TEAL,
            True,
            "e",
        )
        self.text(44, 636, "Expected", 14, SLATE, True)
        self.text(44, 666, "Headless", 14, SLATE, True)
        self.text(44, 696, "2D trace", 14, SLATE, True)
        self.text(44, 726, "Entry step", 14, SLATE, True)
        ref = s.reference_paths[s.index]
        for j, key in enumerate(s.path):
            mid = 190 + 112 * j
            when, actual = s.visits[j]
            active = when <= i and (j + 1 == len(s.visits) or s.visits[j + 1][0] > i)
            if active:
                self.box(mid - 54, 622, 108, 120, NAVY)
            ink = PAPER if active else INK
            accent = CYAN if active else TEAL
            self.text(mid, 636, label(key), 14, ink, True, "center")
            self.text(mid, 666, label(ref[j]), 14, ink, False, "center")
            self.text(
                mid, 696, label(actual) if when <= i else "—", 14, ink, True, "center"
            )
            self.text(
                mid, 726, str(when) if when <= i else "—", 16, accent, True, "center"
            )
        if i >= p.end:
            note = f"Rear cleared the destination at step {p.end}. All {len(s.path)} recorded sections matched."
        else:
            row = p.rows[i]
            held = [
                label(section.key)
                for section in p.sections
                if section.id in row["held"]
            ]
            note = "Car holds   " + "   +   ".join(held)
            if len(held) > 1:
                note += "     ·     The front has crossed. The rear still holds the previous section."
        self.text(44, 767, note, 15, INK, True)
        self.text(44, 801, p.request["id"], 14, SLATE)
        self.text(922, 801, "One isolated car per path", 14, SLATE, True, "e")
        self.text(
            44,
            831,
            "Section numbers follow travel direction. Lane changes and island streets are outside this test.",
            14,
            SLATE,
        )

    def evidence(self):
        s = self.study
        a = s.audit
        c = s.crossings
        self.box(959, 194, 337, 425, WASH)
        self.text(
            978,
            222,
            "Test copy" if s.fault else "Network coverage",
            21,
            WARN if s.fault else INK,
            True,
        )
        if s.fault:
            self.text(978, 255, "Original driving trace unchanged", 15, SLATE)
            for i, (key, title) in enumerate(
                (
                    ("missing", "Missing link"),
                    ("extra", "Unexpected link"),
                    ("illegal", "Illegal crossing"),
                    ("unreachable", "Lost path"),
                )
            ):
                y = 293 + i * 70
                self.text(978, y, f"{title}    {len(a[key])}", 16, WARN, True)
                if a[key]:
                    src, dest = a[key][0]
                    self.text(978, y + 26, f"{name(src)}  →  {name(dest)}", 14, INK)
            self.text(978, 570, "The path total is unchanged.", 15, INK, True)
            self.text(978, 597, "One wrong path replaced a valid one.", 14, SLATE)
        else:
            count = sum(p.end <= self.p.step for p in s.probes)
            for i, (caption, value) in enumerate(
                (
                    ("Probes finished", f"{count} / {len(s.probes)}"),
                    ("Pairs checked", a["pairs"]),
                    ("No path by design", a["rejected"]),
                    ("Lost paths", len(a["unreachable"])),
                    ("Missing links", len(a["missing"])),
                    ("Unexpected links", len(a["extra"])),
                    ("Illegal crossings", len(a["illegal"])),
                )
            ):
                y = 262 + i * 37
                self.text(978, y, caption, 16, INK)
                self.text(1274, y, str(value), 18, TEAL, True, "e")
            self.box(978, 508, 296, 2, "#c4d8d4")
            self.text(978, 534, "Complete recording", 16, INK, True)
            self.text(
                978,
                563,
                f"{c['covered']} / {a['connectors']} links crossed  ·  {c['crossings']} crossings",
                15,
                TEAL,
                True,
            )
            self.text(
                978,
                593,
                f"{a['grade_checks']} lower-road checks  ·  no access",
                14,
                SLATE,
            )
        self.box(959, 630, 337, 219, NAVY)
        self.text(978, 659, "One worker vs two", 18, PAPER, True)
        result = s.result
        self.text(
            978,
            690,
            f"{result['matched']} / {result['total']} steps match"
            if result["passed"]
            else "Mismatch",
            18,
            CYAN if result["passed"] else GOLD,
            True,
        )
        self.text(978, 735, "Window vs headless", 18, PAPER, True)
        proof = self.proof
        if proof is None:
            status = "Use Check replay above."
        elif proof["passed"]:
            status = f"Verified  {proof['matched']} / {proof['total']} steps"
        elif proof.get("first"):
            status = f"Mismatch at record {proof['first']['record']}"
        else:
            status = "Recording unavailable"
        self.text(978, 766, status, 16, PAPER)
        self.text(978, 821, "Synthetic lane assignments", 14, GOLD, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    study = Study(args.seed)
    root = tk.Tk()
    CoverageWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
