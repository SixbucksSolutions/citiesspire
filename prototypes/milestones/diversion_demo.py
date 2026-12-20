"""Follow a closure decision through a finite receiving lane."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow, H, W
from diversion_playback import Playback
from diversion_study import Study
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL
from route_view import ROAD, ribbon, route_y

CORAL = "#ffab98"
STOPS = (
    ("start", "Start"),
    ("approach", "Approach"),
    ("closure", "Closure"),
    ("fork", "Fork"),
    ("surface", "Surface"),
    ("waiting", "Waiting"),
    ("release", "Release"),
    ("final", "Final"),
)
MODES = (("original", "Original"), ("detour", "Close turn"), ("isolated", "Close both"))


def station(pos):
    """Map logical station to schematic pixels; this is not a calibrated map."""
    return 64 + pos * 1.30


def message(payload):
    """Describe only the displayed state, without predicting trip completion."""
    if payload["phase"] == "final":
        if payload["route"] == "none":
            return (
                "Only vehicle 38 cleared the exit.",
                "Vehicle 60 lost both turns. Its trip ends at the junction with no travel time credited.",
            )
        return (
            "Both vehicles cleared the exit.",
            "Choose Close both to see what happens when the last legal turn disappears.",
        )
    if payload["route"] == "none" and payload["closed"] == 2:
        if payload["phase"] == "waiting":
            return (
                "Vehicle 38 is waiting. Vehicle 60 has no route.",
                "Opening the gate can help 38 finish. It cannot restore either turn for 60.",
            )
        if payload["phase"] == "release":
            return (
                "The gate opens for vehicle 38.",
                "Vehicle 60 stays in the unserved count because neither turn is legal.",
            )
        return (
            "No connected turn remains for vehicle 60.",
            "Unserved means the driver has no legal way forward. Vehicle 38 is already past the split.",
        )
    if payload["phase"] == "fork" and payload.get("mode") == "original":
        return (
            "Vehicle 60 enters the direct freeway branch.",
            "Its approach and junction history stays recorded. Both turns remain open.",
        )
    return {
        "start": (
            "One driver, three closure cases",
            "Press Play. Vehicle 60 is gold. Vehicle 38 is already ahead.",
        ),
        "approach": (
            "Vehicle 60 approaches the fork.",
            "The route decision will preserve every road it has already entered.",
        ),
        "closure": (
            "The turn restriction is now effective.",
            "Vehicle 60 has not received the report yet. Its decision is still ahead.",
        ),
        "fork": (
            "Vehicle 60 learns of the closure and starts changing lanes.",
            "The plan now uses the surface road. The driver still has to reach it.",
        ),
        "surface": (
            "Vehicle 60 enters the surface branch.",
            "The driver has now traveled on three roads. The receiving lane is next.",
        ),
        "waiting": (
            "A connected route can still require a real wait.",
            "Both drivers still have a route. They share a finite lane behind the closed gate.",
        ),
        "release": (
            "The downstream gate opens.",
            "Vehicles still need space and travel time to clear the receiving lane.",
        ),
        "motion": (
            "Follow the gold vehicle through its selected route.",
            "Both branches rejoin one finite receiving lane before the exit.",
        ),
    }[payload["phase"]]


class DiversionWindow(ComparisonWindow):
    def __init__(self, root, *, studies=None, directory=None):
        self.studies = studies if studies is not None else build_studies(42)
        super().__init__(
            root, "Diversion", self.studies["original"], Playback, directory
        )

    def select(self, mode):
        if mode == self.study.mode:
            return
        self.cancel()
        self.proof = None
        self.study = self.studies[mode]
        self.p.select(self.study)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (mode, label) in enumerate(MODES):
            self.button(
                20 + i * 130,
                80,
                120,
                label,
                lambda m=mode: self.select(m),
                active=self.study.mode == mode,
            )
        for i, (key, label) in enumerate(STOPS):
            at = 0 if key == "start" else self.study.holds.get(key)
            if at is not None:
                self.button(
                    430 + i * 108,
                    80,
                    100,
                    label,
                    lambda t=at: self.seek(t),
                    active=self.p.step == at,
                )
        sample = self.study.sample(self.p.step)
        payload = self.study.payload(self.p.step)
        self.road(sample)
        self.history(sample)
        self.summary(payload)
        title, detail = message(payload)
        self.box(24, 682, 898, 164, WASH)
        self.text(44, 714, title, 23, INK, True)
        self.text(44, 753, detail, 16, SLATE)
        self.text(
            44,
            797,
            "Schematic road · schematic distance · not calibrated to a real corridor",
            15,
            SLATE,
        )
        self.text(
            44,
            825,
            "Space plays / pauses     ← / → moves one step     Check replay verifies the file",
            15,
            SLATE,
        )

    def road(self, sample):
        self.text(25, 163, "LIVE ROAD", 15, TEAL, True)
        self.text(203, 163, "Gold 60 · tracked driver", 16, INK, True)
        self.text(560, 163, "Pale blue · other traffic", 16, SLATE)
        kinds = "   ·   ".join(
            f"{row['kind'].capitalize()} {row['slot']}" for row in sample["vehicles"]
        )
        self.box(24, 193, 898, 317, NAVY)
        self.text(44, 254, kinds or "No vehicles on the road", 14, PAPER)
        ribbon(self, station, 0, 600, 0, 324, 50, 22, ROAD)
        ribbon(self, station, 0, 500, 24, 324, 50, 22, ROAD)
        for pos in range(0, 230, 20):
            self.box(station(pos), 347, 15, 2, PAPER)
        for pos in (30, 230, 350, 500):
            self.box(station(pos), 296, 1, 12, PAPER)
        for pos, title in (
            (12, "Approach"),
            (130, "Junction"),
            (290, "Split"),
            (425, "Rejoin"),
            (550, "Receiver"),
        ):
            self.text(station(pos), 227, title, 14, PAPER, True, "center")
        self.text(station(290), 280, "Direct freeway", 16, PAPER, True, "center")
        self.text(station(290), 451, "Surface detour", 16, PAPER, True, "center")
        closed = sample["closed"]
        for lane in range(closed):
            yy = route_y(232, lane * 24, 324, 50)
            self.box(station(232), yy - 18, 8, 36, CORAL)
            self.text(station(220), yy, "×", 25, "#ffddd4", True, "center")
        gate = sample["gate_open"]
        self.box(station(560), 298, 4, 52, MINT if gate else CORAL)
        self.text(
            station(555),
            465,
            "Gate open" if gate else "Gate closed",
            15,
            MINT if gate else CORAL,
            True,
            "center",
        )
        self.box(station(600), 298, 3, 52, PAPER)
        self.text(station(600), 280, "Exit", 15, PAPER, True, "center")
        for row in sample["vehicles"]:
            xx = station(row["x"])
            yy = route_y(row["x"] - row["length"] / 2, row["y"], 324, 50)
            width = row["length"] * 1.30
            focus = row["slot"] == 60
            if focus:
                ribbon(
                    self,
                    station,
                    row["x"] - row["length"] - 3,
                    row["x"] + 3,
                    row["y"],
                    324,
                    50,
                    18,
                    PAPER,
                )
            ribbon(
                self,
                station,
                row["x"] - row["length"],
                row["x"],
                row["y"],
                324,
                50,
                14,
                GOLD if focus else "#a9dfff",
            )
            self.text(xx - width / 2, yy, str(row["slot"]), 14, NAVY, True, "center")
        self.text(
            44,
            481,
            "Closure bars mark unavailable turns. Traffic already beyond them continues.",
            15,
            PAPER,
        )

    def history(self, sample):
        self.text(25, 548, "VEHICLE 60 · ENTERED ROADS", 15, TEAL, True)
        history = sample["history"]
        self.text(
            25,
            586,
            "  →  ".join(history) if history else "Not yet admitted",
            21,
            INK,
            True,
        )
        self.text(
            25,
            630,
            f"Status  {sample['status']}     /     Route  {sample['route']}",
            17,
            SLATE,
            True,
        )

    def summary(self, payload):
        self.box(944, 132, W - 944, H - 132, SOFT)
        self.text(968, 167, "Demand accounting", 23, INK, True)
        self.text(968, 202, "Displayed step, all issued trips", 15, SLATE)
        for i, (key, label) in enumerate(
            (
                ("completed", "Completed"),
                ("queued", "Queued now"),
                ("unfinished", "Unfinished"),
                ("unserved", "Unserved"),
            )
        ):
            yy = 254 + i * 70
            self.text(968, yy, label, 18, INK, True)
            self.text(1288, yy, str(payload[key]), 29, INK, True, "e")
        self.text(968, 515, "Queued is part of unfinished.", 16, SLATE)
        self.text(968, 547, "Unserved means no route.", 16, SLATE)
        self.text(968, 579, "Waiting means no space yet.", 16, SLATE)
        self.box(944, 632, W - 944, H - 632, NAVY)
        proof = self.proof if self.proof is not None else self.study.result
        self.text(968, 669, "Replay evidence", 21, PAPER, True)
        self.text(
            968,
            709,
            "Verified" if proof["passed"] else "Verification failed",
            20,
            MINT if proof["passed"] else CORAL,
            True,
        )
        self.text(
            968,
            749,
            f"{proof['matched']} / {proof['total']} matching records",
            16,
            PAPER,
        )
        self.text(
            968,
            791,
            "Window recording" if self.proof is not None else "Study comparison",
            16,
            PAPER,
        )
        first = proof.get("first")
        detail = (
            f"First difference at step {first.get('step', first.get('tick'))}"
            if first
            else "Recording unavailable"
            if proof.get("unavailable")
            else "Use Check replay to test the file."
        )
        self.text(968, 826, detail, 15, PAPER)


def build_studies(seed):
    return {mode: Study(seed, mode=mode) for mode, _ in MODES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    studies = build_studies(args.seed)
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    DiversionWindow(root, studies=studies)
    root.mainloop()


if __name__ == "__main__":
    main()
