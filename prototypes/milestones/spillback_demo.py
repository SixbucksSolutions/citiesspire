"""Synchronized Rust crossings with a fixed magnifier over the Oakland exit."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from native_case_playback import NativePlayback
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL
from spillback_study import MODES, Study
from spillback_telemetry import LABELS, safe_fields

ROAD = "#284553"
POCKET = "#005850"
SALMON = "#ffab91"
BLUE = "#ade2ff"
DETAIL_START = 1160
DETAIL_END = 1525


class Playback(NativePlayback):
    namespace = "spillback"
    fields = staticmethod(safe_fields)


def note(study, step):
    row = study.at("held", step)
    r = row["receiver"]
    if step == study.end:
        return f"All trips finished. The gate added {study.delay:,} travel steps across the ten trips."
    if step == study.holds["release"]:
        return "The gate just opened. All three spaces are still occupied."
    if step == study.holds["space"]:
        return "Car 0’s rear cleared the gate. A new car can start moving into that space next step."
    if step == study.holds["last_entry"]:
        return "Car 9 entered last. The bridge queue is gone, even though the exit is full again."
    if r["open"]:
        return "The gate is open. Each vehicle keeps its space until its rear clears the gate."
    if r["deck_queue"]:
        return "The queue now reaches back onto the bridge. L_E1 can still carry through traffic."
    if not r["free"]:
        return (
            "All three spaces are taken. Watch car 5 approach the line from the left."
        )
    if r["leader"] is not None:
        return f"Car {r['leader']} stopped at the gate. Other vehicles can still enter the exit."
    if r["used"]:
        return "Car 0 is inside the exit and approaching the closed gate."
    return "Same ten trips, same roads. Only the lower gate holds traffic back."


def color(row):
    if row["stopped"]:
        return SALMON
    return GOLD if row["slot"] == 0 else BLUE


class SpillbackWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root,
            "Exit spillback",
            study if study is not None else Study(),
            Playback,
            directory,
        )

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (key, step) in enumerate({"start": 0, **self.study.holds}.items()):
            self.button(
                24 + 142 * i,
                80,
                134,
                LABELS[key],
                lambda at=step: self.seek(at),
                active=self.p.step == step,
            )
        if self.p.complete:
            self.ledger()
        else:
            for i, mode in enumerate(MODES):
                self.map_row(148 + 255 * i, mode)
        self.sidebar()
        self.footer()

    def map_row(self, top, mode):
        row = self.study.at(mode, self.p.step)
        layout = self.study.config["layout"]
        r = row["receiver"]
        release = self.study.config["variants"]["held"]["release"]
        title = (
            "A    Always open" if mode == "open" else f"B    Held until step {release}"
        )
        self.box(24, top, 896, 242, NAVY)
        self.text(44, top + 25, title, 19, PAPER, True)
        self.text(
            445,
            top + 25,
            "San Francisco   →   Bay Bridge   →   Oakland",
            15,
            PAPER,
            True,
            "center",
        )
        self.text(
            899,
            top + 25,
            f"{row['counts']['completed']} / 10 finished",
            16,
            CYAN,
            True,
            "e",
        )
        # The small overview preserves both through lanes and the approach ramp.
        # The fixed bracket identifies exactly which part is enlarged below.
        scale = 766 / DETAIL_END
        left = 128
        y = top + 55
        for lane, length in enumerate(
            (layout["length"], layout["length"], layout["merge_end"])
        ):
            self.box(left, y + lane * 10, length * scale, 8, ROAD)
        self.text(44, y + 9, "Route  →", 14, PAPER, True)
        self.box(left + layout["deck_start"] * scale, y - 4, 2, 25, PAPER)
        self.box(left + layout["deck_end"] * scale, y - 4, 2, 25, PAPER)
        self.box(
            left + DETAIL_START * scale,
            y + 24,
            (DETAIL_END - DETAIL_START) * scale,
            3,
            CYAN,
        )
        for v in row["vehicles"]:
            self.box(
                left + (v["x"] - v["length"]) * scale,
                y + v["y"] * 10 / 24,
                v["length"] * scale,
                8,
                color(v),
            )
        self.detail(top, row)
        self.text(
            44, top + 221, f"Exit spaces free    {r['free']} / 3", 15, PAPER, True
        )
        self.text(
            345, top + 221, f"Stopped on deck    {r['deck_queue']}", 15, PAPER, True
        )
        self.text(
            898,
            top + 221,
            "Gate open" if r["open"] else "Gate closed",
            16,
            CYAN if r["open"] else SALMON,
            True,
            "e",
        )

    def detail(self, top, row):
        def x(station):
            return 128 + (station - DETAIL_START) * 766 / (DETAIL_END - DETAIL_START)

        pocket = self.study.config["inputs"]["receiver"]
        a, b = x(pocket["start"]), x(pocket["gate"])
        y = top + 132
        self.text(128, y - 27, "Deck edge", 14, PAPER, True)
        self.text((a + b) / 2, y - 27, "Exit storage", 14, CYAN, True, "center")
        self.text(898, y - 27, "To Oakland →", 14, PAPER, True, "e")
        for index, label in enumerate(("L_E1 →", "L_E2 →")):
            cy = y + 40 * index
            self.text(44, cy, label, 15, PAPER, True)
            self.box(128, cy - 18, x(1500) - 128, 36, ROAD)
        self.box(a, y + 22, b - a, 36, POCKET)
        self.box(a - 1, y - 20, 2, 80, PAPER)
        self.box(x(1500), y - 20, 2, 80, PAPER)
        if row["receiver"]["open"]:
            for offset in (17, 58):
                self.box(b - 2, y + offset, 4, 5, CYAN)
        else:
            self.box(b, y + 19, 5, 42, SALMON)
        for v in row["vehicles"]:
            if v["x"] <= DETAIL_START:
                continue
            front = x(v["x"])
            rear = x(max(DETAIL_START, v["x"] - v["length"]))
            cy = y + (v["lane"] - 1) * 40
            self.box(rear, cy - 13, front - rear, 26, color(v))
            if front - rear > 19:
                self.text(
                    (front + rear) / 2, cy, str(v["slot"]), 14, NAVY, True, "center"
                )

    def sidebar(self):
        self.box(940, 148, 356, 497, WASH)
        self.text(962, 179, "Exit comparison", 22, INK, True)
        self.text(962, 216, "Same step", 15, SLATE, True)
        for i, label in enumerate(("A", "B")):
            self.text(1180 + 87 * i, 216, label, 16, TEAL, True, "e")
        for i, label in enumerate(
            (
                "Exit spaces free",
                "Stopped leader",
                "Deck queue",
                "Finished",
                "Unfinished",
                "Wait steps",
            )
        ):
            y = 258 + 43 * i
            self.text(962, y, label, 16, INK, True)
            for j, mode in enumerate(MODES):
                row = self.study.at(mode, self.p.step)
                r, c = row["receiver"], row["counts"]
                value = (
                    r["free"],
                    "—" if r["leader"] is None else f"#{r['leader']}",
                    r["deck_queue"],
                    c["completed"],
                    c["unfinished"],
                    f"{c['waiting']:,}",
                )[i]
                self.text(1180 + j * 87, y, str(value), 18, TEAL, True, "e")
        self.box(961, 498, 312, 2, "#c5d6d4")
        self.text(962, 525, "Unfinished includes future trips.", 15, SLATE)
        self.text(962, 554, "Wait steps add up across drivers.", 15, SLATE)
        self.text(962, 594, "L_E1    Through to Oakland", 16, INK, True)
        self.text(962, 620, "L_E2    Exit to Oakland", 16, INK, True)

    def ledger(self):
        self.box(24, 148, 896, 497, NAVY)
        self.text(47, 180, "Final trip ledger", 22, PAPER, True)
        self.text(
            896, 180, "Travel steps from request to rear clearance", 15, CYAN, True, "e"
        )
        for x, title in (
            (47, "Vehicle"),
            (245, "Destination"),
            (547, "A   Open"),
            (712, "B   Held"),
            (888, "Added"),
        ):
            self.text(x, 224, title, 16, PAPER, True, "w" if x < 500 else "e")
        baseline, held = (self.study.rows[k][-1]["summary"]["trips"] for k in MODES)
        for i, (a, b) in enumerate(zip(baseline, held, strict=True)):
            y = 259 + i * 32
            if i % 2 == 0:
                self.box(38, y - 15, 866, 30, ROAD)
            self.text(47, y, f"{a['kind'].title()} {a['slot']}", 16, PAPER, True)
            self.text(
                245,
                y,
                "Through" if self.study.config["demand"][i]["lane"] == 1 else "Exit",
                16,
                PAPER,
            )
            self.times(y, a["travel"], b["travel"])
        self.text(47, 606, "All 10 trips finished", 18, CYAN, True)
        self.times(606, *(self.study.totals[k]["travel"] for k in MODES))

    def times(self, y, a, b):
        self.text(547, y, f"{a:,}", 16, PAPER, True, "e")
        self.text(712, y, f"{b:,}", 16, PAPER, True, "e")
        self.text(
            888,
            y,
            f"+{b - a:,}" if a != b else "0",
            16,
            GOLD if b > a else CYAN,
            True,
            "e",
        )

    def footer(self):
        self.box(24, 663, 896, 186, WASH)
        self.text(44, 694, note(self.study, self.p.step), 17, INK, True)
        if self.p.complete:
            delta = self.study.totals["held"]["end"] - self.study.totals["open"]["end"]
            self.text(
                44,
                738,
                f"The last vehicle cleared {delta} steps later. All four through trips kept their original times.",
                16,
                SLATE,
            )
        else:
            for i, (label, tint) in enumerate(
                (
                    ("Car 0", GOLD),
                    ("Moving", BLUE),
                    ("Stopped", SALMON),
                    ("Enlarged area", CYAN),
                )
            ):
                x = 44 + i * 202
                self.box(x, 725, 25, 20, NAVY)
                self.box(x + 3, 728, 19, 14, tint)
                self.text(x + 38, 734, label, 15, INK, True)
        self.text(
            44,
            780,
            "The gate controls discharge. A vehicle needs a free space at the start of a step to enter.",
            16,
            SLATE,
        )
        self.text(
            44,
            818,
            "← / →   Step once      ·      Space   Play or pause      ·      Synthetic traffic, uncalibrated map units",
            15,
            SLATE,
        )
        self.box(940, 663, 356, 186, NAVY)
        self.text(962, 692, "Rust and Python", 18, PAPER, True)
        counts = [self.study.checks[k]["matched"] for k in MODES]
        self.text(
            962,
            724,
            f"A   {counts[0]:,}     B   {counts[1]:,}   records match",
            16,
            CYAN,
            True,
        )
        self.text(962, 773, "Paired recording", 18, PAPER, True)
        proof = self.proof
        status = (
            "Use Check replay above."
            if not proof
            else (
                f"Verified   {proof['matched']:,} / {proof['total']:,}"
                if proof["passed"]
                else "Could not verify recording"
            )
        )
        self.text(962, 810, status, 16, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=(42,), default=42)
    parser.parse_args()
    study = Study()
    root = tk.Tk()
    SpillbackWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
