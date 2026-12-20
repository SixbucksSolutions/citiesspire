"""Native route playback with a complete directed road and explicit evidence."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from diversion_demo import CORAL, MODES
from diversion_flow import APPROACH, FORK, LENGTH, RECEIVER, RETURN, STOP_X
from native_route_playback import Playback
from native_route_study import Study
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL
from route_view import ROAD, ribbon, route_y

LABELS = {
    "report": "Report",
    "approach": "Approach",
    "closure": "Closure",
    "decision": "Decision",
    "branch": "Branch",
    "waiting": "Waiting",
    "release": "Release",
    "final": "Final",
}


def station(pos):
    return 135 + 1.18 * pos


def planned_suffix(sample, plan):
    """Use the engine's last actual plan and display only unentered roads."""
    if sample["status"] == "pending":
        return "Awaiting departure"
    if plan is None:
        return "No legal continuation"
    suffix = plan[len(sample["history"]) :]
    if suffix:
        return " → ".join(suffix)
    return "Trip complete" if sample["status"] == "completed" else "On the final road"


def state_note(sample):
    waiting = [str(v["slot"]) for v in sample["vehicles"] if v["stopped"]]
    if sample["status"] == "unserved":
        if waiting and not sample["gate_open"]:
            return "Truck 38 is waiting. Car 60 has no legal turn and is unserved."
        return "Car 60 is unserved. Opening the gate cannot restore its route."
    if waiting and not sample["gate_open"]:
        return f"Waiting at the gate · {', '.join(waiting)}. A legal route still needs exit space."
    if sample["status"] == "completed":
        return "Both trips finished after their rears cleared the exit."
    if sample["status"] == "pending":
        return "Truck 38 enters first. Car 60 has yet to depart."
    if sample["gate_open"]:
        return "The gate is open. Vehicles still need room to clear the exit."
    if sample["closed"] and not sample["informed"]:
        return "The restriction is active. Car 60 has yet to receive the warning."
    if sample["route"] == "surface":
        return "Car 60 detours. Truck 38 had already taken the freeway."
    return "Car 60 plans to take the freeway. The downstream gate is closed."


class NativeRouteWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root,
            "Rust routes",
            study if study is not None else Study(),
            Playback,
            directory,
        )

    def select(self, mode, late=None):
        late = self.study.late if late is None else late
        if mode == self.study.mode and late == self.study.late:
            return
        self.cancel()
        self.proof = None
        self.p.select(mode, late)
        self.study = self.p.study
        self.draw()

    def timing(self, late):
        self.select(
            "detour" if self.study.mode == "original" else self.study.mode, late
        )

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (mode, label) in enumerate(MODES):
            self.button(
                20 + 130 * i,
                80,
                120,
                label,
                lambda m=mode: self.select(m),
                active=mode == self.study.mode,
            )
        for i, (late, label) in enumerate(((False, "Early 28"), (True, "Late 32"))):
            self.button(
                430 + i * 140,
                80,
                130,
                label,
                lambda late=late: self.timing(late),
                active=self.study.mode != "original" and self.study.late == late,
            )
        sample = self.study.sample(self.p.step)
        payload = self.study.payload(self.p.step)
        self.road(sample)
        stops = [("start", 0), *self.study.holds.items()]
        for i, (key, step) in enumerate(stops):
            self.button(
                24 + i * 142,
                140,
                134,
                LABELS.get(key, "Start"),
                lambda step=step: self.seek(step),
                active=self.p.step == step,
            )
        self.history(sample)
        self.summary(payload)
        self.box(24, 682, 898, 164, WASH)
        self.text(44, 711, state_note(sample), 16, INK, True)
        timing = self.study.timing
        if timing:
            first = f"First report difference · city tick {timing['first_report']}     |     Early {timing['early']['informed']}   /   Late {timing['late']['informed']}"
            decision = f"Route decision · early step {timing['early']['decision']}     |     late step {timing['late']['decision']}"
        else:
            first = "Both turns remain available. Warning timing has no effect."
            decision = "Choose Early 28 or Late 32 to close the freeway turn."
        self.text(44, 748, first, 16, SLATE)
        self.text(44, 781, decision, 16, SLATE)
        self.text(
            44,
            819,
            "One-way approach  ·  Gold car 60  ·  Blue truck 38  ·  Cyan marks both reserved lanes",
            15,
            SLATE,
        )

    def road(self, sample):
        self.box(24, 193, 898, 317, NAVY)
        self.text(44, 221, "JUNCTION   /   EASTBOUND →", 16, PAPER, True)
        self.text(
            900,
            221,
            f"City tick {sample['city_tick']}    ·    {2 - sample['closed']} of 2 turns open",
            16,
            PAPER,
            True,
            "e",
        )
        for lane, label in enumerate(("L_E1 →", "L_E2 →")):
            y = 319 + lane * 55
            self.text(38, y, label, 14, PAPER, True)
            end = RECEIVER if lane else LENGTH
            ribbon(self, station, 0, end, lane * 24, 319, 55, 23, ROAD)
        for position in (APPROACH, FORK, RETURN, RECEIVER):
            self.box(station(position), 296, 1, 15, PAPER)
        for pos, title in (
            (18, "US-101"),
            (132, "Junction"),
            (290, "Freeway"),
            (425, "Rejoin"),
            (523, "Receiver"),
            (600, "Exit"),
        ):
            self.text(station(pos), 269, title, 14, PAPER, True, "center")
        self.text(station(290), 451, "Surface detour", 15, PAPER, True, "center")
        for lane in range(sample["closed"]):
            yy = route_y(FORK, lane * 24, 319, 55)
            self.box(station(FORK), yy - 21, 6, 42, CORAL)
            self.text(station(FORK) - 11, yy, "×", 18, PAPER, True, "center")
        gate = sample["gate_open"]
        self.box(station(STOP_X), 293, 4, 53, PAPER if gate else CORAL)
        self.text(
            station(STOP_X),
            374,
            "Gate open" if gate else "Gate closed",
            14,
            PAPER,
            True,
            "center",
        )
        self.box(station(LENGTH), 293, 3, 53, PAPER)
        for row in sample["vehicles"]:
            x = station(row["x"])
            rear = row["x"] - row["length"]
            y = route_y(row["x"] - row["length"] / 2, row["y"], 319, 55)
            if row["target"] is not None:
                for lane in row["lanes"]:
                    ribbon(
                        self,
                        station,
                        rear - 2,
                        row["x"] + 2,
                        (lane - 1) * 24,
                        319,
                        55,
                        20,
                        "",
                        outline=CYAN,
                    )
            ribbon(
                self,
                station,
                rear,
                row["x"],
                row["y"],
                319,
                55,
                13,
                GOLD if row["slot"] == 60 else "#a9dfff",
            )
            self.text(
                (x + station(rear)) / 2, y, str(row["slot"]), 12, NAVY, True, "center"
            )
        report = (
            ("Warning received" if sample["informed"] else "No warning yet")
            if self.study.mode != "original"
            else "No warning required"
        )
        self.text(44, 473, report, 16, CYAN, True)
        self.text(
            900,
            473,
            "Closed entries in coral · traffic past the fork continues",
            15,
            PAPER,
            False,
            "e",
        )

    def history(self, sample):
        self.text(25, 543, "CAR 60   /   ROADS ENTERED", 15, TEAL, True)
        self.text(
            25,
            577,
            " → ".join(sample["history"]) or "Awaiting departure",
            18,
            INK,
            True,
        )
        self.text(25, 615, "CURRENT STATUS", 15, TEAL, True)
        self.text(25, 648, sample["status"].title(), 18, INK, True)
        self.text(495, 543, "ROADS STILL PLANNED", 15, TEAL, True)
        self.text(
            495,
            577,
            planned_suffix(sample, self.study.plans[self.p.step]),
            17,
            INK,
            True,
        )
        self.text(495, 615, "CHOSEN BRANCH", 15, TEAL, True)
        self.text(
            495,
            648,
            "Pending" if sample["status"] == "pending" else sample["route"].title(),
            18,
            INK,
            True,
        )

    def summary(self, payload):
        # Shift the inherited evidence panel beneath checkpoint navigation.
        self.box(944, 193, 376, 653, WASH)
        self.text(968, 222, "Demand accounting", 23, INK, True)
        for i, (key, label) in enumerate(
            (
                ("completed", "Completed"),
                ("queued", "Queued now"),
                ("unfinished", "Unfinished"),
                ("unserved", "Unserved"),
            )
        ):
            y = 270 + i * 49
            self.text(968, y, label, 18, INK, True)
            self.text(1288, y, str(payload[key]), 27, INK, True, "e")
        self.text(968, 463, "Queued is part of unfinished.", 16, SLATE)
        self.text(968, 494, "Unserved = no connected route.", 16, SLATE)
        self.box(944, 526, 376, 320, NAVY)
        result = self.study.result
        self.text(968, 561, "Rust ↔ independent Python", 19, PAPER, True)
        self.text(
            968,
            599,
            "Identical committed records" if result["passed"] else "Comparison differs",
            18,
            PAPER,
            True,
        )
        self.text(
            968, 634, f"{result['matched']} / {result['total']} matching", 18, PAPER
        )
        proof = self.proof
        self.text(968, 681, "Window recording replay", 19, PAPER, True)
        self.text(
            968,
            717,
            "Use Check replay above."
            if proof is None
            else "Verified"
            if proof["passed"]
            else "Verification failed",
            18,
            PAPER,
        )
        if proof is not None:
            self.text(
                968, 753, f"{proof['matched']} / {proof['total']} matching", 17, PAPER
            )
        decision = payload["decision"]
        self.text(
            968,
            804,
            "No closure decision" if decision < 0 else f"Decision step {decision}",
            18,
            PAPER,
        )


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42, choices=(42,))
    parser.add_argument("--mode", choices=[key for key, _ in MODES], default="detour")
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    study = Study(args.seed, mode=args.mode, late=not args.early)
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    NativeRouteWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
