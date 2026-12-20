"""Inspect a resumed Rust crossing and the first changed command outcome."""

import tkinter as tk
from functools import partial

from comparison_window import GOLD, WASH, ComparisonWindow
from native_corridor_map import CAR, STOPPED, TEXT, TRUCK, draw
from native_corridor_study import vehicle
from native_restore_playback import Playback
from native_restore_study import AFTER, FIRST, GATE, Study
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL

TABS = (
    "Checkpoint",
    "Resume",
    "Clear W4",
    "Before",
    "Gate",
    "Delay gate",
    "Restore",
    "Final",
)


def insight(phase):
    return {
        "checkpoint": "Saved after step 418. Truck 101 is changing lanes across the island boundary.",
        "resume": "Step 419 came from a fresh Rust process. The truck still holds all four sections.",
        "clear_w4": "The truck’s rear cleared W4. Only W3 remains reserved.",
        "before": "One step before the gate opens, both histories still match.",
        "gate": "Oakland opens at 980. Choose Delay gate to see what changes after one extra step.",
        "difference": "First difference at 980. The delayed gate keeps three more vehicles stopped.",
        "final": "All 26 trips finished. The 716 steps after the save match uninterrupted execution.",
    }.get(phase, "Following the saved crossing.")


class NativeRestoreWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "Rust restore", study or Study(), Playback, directory)

    def preview(self):
        self.cancel()
        self.p.preview()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        data = self.p.payload()["native_restore"]
        step = self.p.step
        delayed = data["delayed"]
        for i, title in enumerate(TABS):
            if title == "Delay gate":
                fn = self.preview
                active = delayed
            else:
                at = s.holds.get(title, GATE)
                fn = partial(self.seek, at)
                active = not delayed and title != "Restore" and at == step
            self.button(24 + 160 * i, 80, 152, title, fn, active=active)
        self.text(24, 158, "Oakland release", 16, SLATE, True)
        self.box(170, 140, 152, 36, TEAL if not delayed else GOLD)
        self.text(
            246,
            158,
            "981 · preview" if delayed else "980 · saved",
            15,
            INK if delayed else PAPER,
            True,
            "center",
        )
        for x, color, label in (
            (362, GOLD, "Selected"),
            (486, CAR, "Car"),
            (567, TRUCK, "Truck"),
            (666, STOPPED, "Stopped"),
            (790, CYAN, "Lane change"),
        ):
            self.box(x, 150, 22, 16, NAVY)
            self.box(x + 3, 153, 16, 10, color)
            self.text(x + 31, 158, label, 14, INK, True)
        self.text(1296, 158, f"{data['completed']} / 26 finished", 17, TEAL, True, "e")
        draw(self, s.display(step), east_release=GATE + delayed)
        self.text(24, 604, insight(data["phase"]), 18, INK, True)
        self.text(
            1296, 604, "Truck 101" if s.slot == 101 else "Car 0", 18, TEAL, True, "e"
        )
        self.detail(step)
        self.evidence(delayed)
        self.text(
            24,
            849,
            "Synthetic corridor   ·   Camera and playback stay outside the save. Delay gate shows a separate run. Navigation returns to the saved command.",
            14,
            SLATE,
        )

    def detail(self, step):
        s = self.study
        f = s.display(step)
        self.box(24, 631, 735, 190, WASH)
        if step < GATE - 1:
            truck = vehicle(f, 101)
            self.text(45, 657, "Truck 101    ·    Meter 11 → Fremont", 19, TEAL, True)
            if truck:
                lanes = " + ".join(f"W{n}" for n in truck["lanes"])
                self.text(
                    45,
                    694,
                    f"{lanes}     ·     {len(truck['held'])} section claims     ·     Front at {truck['x']:.4f}",
                    16,
                    INK,
                    True,
                )
            else:
                self.text(45, 694, "The truck has cleared Fremont.", 16, INK, True)
            for i, (label, value) in enumerate(
                (
                    ("Vehicle", s.trips[101]["id"]),
                    ("Citizen", s.trips[101]["driver"]["id"]),
                )
            ):
                self.text(45, 733 + i * 31, label, 15, SLATE, True)
                self.text(132, 733 + i * 31, value, 16, INK)
            self.text(
                45,
                799,
                f"Save    {len(s.checkpoint):,} bytes    ·    {len(s.saved['claims'])} active    ·    2 trips still to depart",
                15,
                TEAL,
                True,
            )
        else:
            self.text(
                45, 657, "Oakland    ·    First difference at step 980", 19, TEAL, True
            )
            for x, label in ((382, "Saved gate"), (600, "Delayed gate")):
                self.text(x, 694, label, 15, SLATE, True, "center")
            for i, label in enumerate(
                ("Gate at 980", "Vehicles queued", "Car 0 speed")
            ):
                self.text(45, 723 + i * 32, label, 16, INK, True)
            for x, r in ((382, s.frames[GATE]), (600, s.late)):
                car = vehicle(r, 0)
                assert car is not None
                for i, value in enumerate(
                    (
                        "Open" if r["receiver"]["open"] else "Closed",
                        str(r["counts"]["queued"]),
                        f"{car['speed']:.2f} units/step",
                    )
                ):
                    self.text(x, 723 + i * 32, value, 16, TEAL, True, "center")

    def evidence(self, delayed):
        s = self.study
        self.box(775, 631, 521, 190, NAVY)
        self.text(793, 657, "Resumed vs uninterrupted", 19, PAPER, True)
        if delayed:
            self.text(
                793,
                698,
                f"{s.changed - FIRST} steps match before the change",
                19,
                GOLD,
                True,
            )
            self.text(793, 730, f"First field    {s.difference['field']}", 15, PAPER)
            self.text(
                793, 755, "Restore returns to the original gate command.", 15, TEXT
            )
        else:
            self.text(
                793,
                698,
                f"{s.clean['matched']} / {s.clean['total']} steps match byte for byte",
                19,
                CYAN,
                True,
            )
            self.text(
                793,
                730,
                f"Saved after {AFTER}    ·    Resumed at {FIRST}    ·    Last step {s.end:,}",
                15,
                PAPER,
            )
            self.text(
                793, 755, f"{s.clean['bytes']:,} bytes compared in Rust", 15, TEXT
            )
        self.box(793, 774, 481, 1, SLATE)
        status = "Check replay verifies the saved run and checkpoint."
        if self.proof:
            status = (
                "Saved run verified    ·    716 resumed steps"
                if self.proof["passed"]
                else "Replay failed. Inspect the saved files."
            )
        self.text(
            793,
            798,
            status,
            15,
            CYAN if self.proof and self.proof["passed"] else GOLD,
            True,
        )


def main():
    study = Study()
    root = tk.Tk()
    NativeRestoreWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
