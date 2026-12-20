"""A two-way native bridge with a controlled Oakland receiving pocket."""

import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from coverage_network import name
from native_corridor_map import CAR, STOPPED, TEXT, TRUCK, draw
from native_corridor_playback import Playback
from native_corridor_study import Study, vehicle
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL


def insight(data):
    held = data["mode"] == "held"
    return {
        "start": "Car 0 starts at Essex on step 12. Truck 101 leaves Oakland for Fremont.",
        "merge": "Car 0 holds the Essex ramp and the E3 approach during the merge.",
        "island": "Car 0 straddles two sections at the island. Its rear still holds the first.",
        "weave": "Truck 101 crosses a section boundary while changing from W4 to W3.",
        "receiver": "All three spaces are occupied. The next car must wait on the deck."
        if held
        else "Oakland is open. Compare Held exit at this same step.",
        "queue": "Three cars are stopped on the deck. Try Open exit at the same step."
        if held
        else "No cars are stopped on the deck. Try Held exit at this same step.",
        "car_exit": "Car 0 has cleared Oakland. The westbound truck is still crossing.",
        "truck_exit": "Truck 101 clears Fremont at the same step in both runs.",
        "release": "Oakland opens. All three spaces stay full until a rear clears the gate.",
        "final": "All 26 trips finished. No active vehicles or lane reservations remain.",
    }.get(
        data["phase"],
        "The two directions share a clock. Only the Oakland release time changes.",
    )


class NativeCorridorWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "Rust corridor", study or Study(), Playback, directory)

    def gate(self, mode):
        self.cancel()
        self.proof = None
        self.p.gate(mode)
        self.draw()

    def focus(self, slot):
        self.cancel()
        self.p.focus(slot)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        for i, (title, t) in enumerate(s.holds.items()):
            self.button(
                24 + i * 142,
                80,
                132,
                title,
                lambda t=t: self.seek(t),
                active=self.p.step == t,
            )
        for i, (title, mode) in enumerate(
            (("Held exit", "held"), ("Open exit", "open"))
        ):
            self.button(
                24 + i * 137,
                141,
                128,
                title,
                lambda m=mode: self.gate(m),
                active=s.mode == mode,
            )
        for i, (title, slot) in enumerate((("Car 0", 0), ("Truck 101", 101))):
            self.button(
                317 + i * 129,
                141,
                120,
                title,
                lambda n=slot: self.focus(n),
                active=s.slot == slot,
            )
        for x, color, label in (
            (597, GOLD, "Selected"),
            (728, CAR, "Car"),
            (811, TRUCK, "Truck"),
            (906, STOPPED, "Stopped"),
            (1033, CYAN, "Lane change"),
        ):
            self.box(x, 151, 22, 16, NAVY)
            self.box(x + 3, 154, 16, 10, color)
            self.text(x + 31, 159, label, 14, INK, True)
        f = self.p.current
        draw(self, f)
        self.text(24, 604, insight(self.p.payload()["native_corridor"]), 18, INK, True)
        self.text(
            1296, 604, f"{f['counts']['completed']} / 26 finished", 18, TEAL, True, "e"
        )
        self.inspector(f)
        self.ledger(f)
        self.text(
            24,
            849,
            "Estimated links   ·   Essex crosses E4 and E5 without joining   ·   37 paths checked   ·   Synthetic trips, distances and gate timings",
            14,
            SLATE,
        )

    def inspector(self, f):
        s = self.study
        slot = s.slot
        trip = s.trips[slot]
        live = vehicle(f, slot)
        self.box(24, 631, 732, 190, WASH)
        label = (
            "Car 0    ·    Essex → Oakland E3"
            if slot == 0
            else "Truck 101    ·    Meter 11 → Fremont"
        )
        self.text(45, 659, label, 19, TEAL, True)
        if live:
            text = name(live["section"])
            if live["stopped"]:
                text += "    ·    Stopped"
            elif len(live["lanes"]) == 2:
                text += "    ·    Changing lanes"
            else:
                text += "    ·    Moving"
            text += f"    ·    {len(live['held'])} section claims"
        elif self.p.step >= s.results[slot]["exit_step"]:
            text = f"Cleared at step {s.results[slot]['exit_step']}    ·    All claims released"
        else:
            text = f"Scheduled for step {trip['arrival']}"
        self.text(45, 697, text, 16, INK, True)
        for i, (k, value) in enumerate(
            (("Vehicle", trip["id"]), ("Citizen", trip["driver"]["id"]))
        ):
            self.text(45, 737 + i * 32, k, 15, SLATE, True)
            self.text(135, 737 + i * 32, value, 16, INK)
        held, opened = (
            next(t for t in s.frames[m][-1]["outcomes"] if t["slot"] == slot)
            for m in ("held", "open")
        )
        self.text(
            45,
            801,
            f"Exit step    ·    Held {held['exit_step']:,}     /     Open {opened['exit_step']:,}     ·     Delay {held['travel'] - opened['travel']:,} steps",
            15,
            TEAL,
            True,
        )

    def ledger(self, f):
        self.box(772, 631, 524, 190, NAVY)
        r = f["receiver"]
        self.text(792, 656, "Oakland pocket", 17, PAPER, True)
        for i in range(3):
            self.box(953 + i * 29, 649, 24, 14, STOPPED if i < r["used"] else SLATE)
        self.text(1274, 656, f"{r['deck_queue']} stopped on deck", 15, PAPER, True, "e")
        c = f["counts"]
        self.text(
            792,
            695,
            f"{c['active']} on road    ·    {c['offmap']} outside    ·    {26 - c['requested']} scheduled later",
            15,
            TEXT,
        )
        self.box(792, 717, 482, 1, SLATE)
        total = self.study.end + 1
        self.text(792, 744, f"{total:,} / {total:,} steps match", 20, CYAN, True)
        self.text(
            792,
            774,
            "Rust with 1 and 2 workers vs Python   ·   76 connections",
            15,
            PAPER,
        )
        label = "Choose Check replay to verify the saved run."
        if self.proof:
            label = (
                f"Replay verified   ·   {self.proof['matched']:,} steps"
                if self.proof["passed"]
                else "Replay check failed. Inspect the recording."
            )
        self.text(792, 801, label, 15, GOLD if self.proof else TEXT, True)


def main():
    study = Study()
    root = tk.Tk()
    NativeCorridorWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
