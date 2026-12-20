"""Inspect the fixed worker boundary before, during and after a queued merge."""

import argparse
import tkinter as tk

from choice_flow import MERGE_END
from comparison_window import GOLD, WASH, ComparisonWindow, H, W
from handoff_playback import Playback
from handoff_study import Study
from handoff_workers import BOUNDARY
from loop_flow import LENGTH, OPEN_STEP, STOP_X
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL

LEFT = 813
SCALE = 1.46
TABS = (
    "Start",
    "Reserve",
    "Queue",
    "Before",
    "Transfer",
    "Receive",
    "Release",
    "Exit",
    "Final",
)
A_COLOR = "#29485c"
B_COLOR = "#075553"
TRUCK = "#9ddfff"
NOTES = {
    "start": (
        "Can the car change workers mid-merge?",
        "Press Play to see the ramp car reserve a second lane.",
    ),
    "reserve": (
        "Car 0 holds both lanes.",
        "The truck ahead is approaching the closed gate.",
    ),
    "queue": (
        "All five vehicles are stopped.",
        "The car still holds both lanes while the queue waits.",
    ),
    "before": (
        "One step before the crossing",
        "A owns the car. Its front is still short of 100.",
    ),
    "transfer": (
        "A moved the car. B now owns it.",
        "The front crossed 100. Both lanes remain reserved.",
    ),
    "receive": (
        "B moves the car for the first time.",
        "The same car continues with both lanes held.",
    ),
    "release": (
        "The rear clears the ramp.",
        "The car releases lane 3 and continues in lane 2.",
    ),
    "exit": (
        "Car 0 has left the road.",
        "The truck is also clear. Three trips remain.",
    ),
    "final": (
        "Five trips finished in both runs.",
        "Check replay compares the saved run with fresh runs.",
    ),
    "motion": (
        "Follow gold car 0 across the boundary.",
        "The letter inside a vehicle shows its current owner.",
    ),
}


def x(pos):
    return 128 + SCALE * pos


def worker(index):
    return "—" if index is None else ("A", "B")[index]


class HandoffWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root, "Handoff", Study() if study is None else study, Playback, directory
        )

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        step = self.p.step
        for i, name in enumerate(TABS):
            stop = self.study.holds.get(name.lower(), 0)
            self.button(
                24 + 142 * i,
                80,
                132,
                name,
                lambda stop=stop: self.seek(stop),
                active=step == stop,
            )
        self.box(24, 148, 765, 46, NAVY)
        for xx, color, title in (
            (40, GOLD, "Car 0"),
            (169, TRUCK, "Truck"),
            (300, CYAN, "Lane held"),
            (478, PAPER, "Letter = owner"),
        ):
            self.box(xx, 165, 21, 12, color)
            self.text(xx + 32, 171, title, 15, PAPER, True)
        self.road(222, step, self.study.one, self.study.single)
        self.road(389, step, self.study.two, self.study.split)
        self.timeline(step)
        self.results(step)

    def road(self, top, step, run, team):
        split = team.workers == 2
        t = self.text
        t(24, top, "Two workers" if split else "One worker", 18, INK, True)
        if split:
            t(x(BOUNDARY), top, "A  |  B    at 100", 15, TEAL, True, "center")
        else:
            t(x(BOUNDARY), top, "A throughout", 15, SLATE, True, "center")
        closed = step < OPEN_STEP
        t(414, top, "Gate closed" if closed else "Gate open", 15, INK, True)
        t(x(LENGTH), top, "Exit", 15, SLATE, True, "center")
        y = top + 23
        self.box(24, y, 765, 98, SOFT)
        self.box(24, y, 60, 98, NAVY)
        for i, label in enumerate(("Lane 2", "Ramp 3")):
            t(54, y + 24 + i * 49, label, 13, PAPER, True, "center")
        for i, end in enumerate((LENGTH, MERGE_END)):
            self.box(84, y + i * 49, x(end) - 84, 49, A_COLOR)
            if split:
                self.box(x(BOUNDARY), y + i * 49, x(end) - x(BOUNDARY), 49, B_COLOR)
        for xx in range(92, int(x(MERGE_END)) - 16, 34):
            self.box(xx, y + 48, 16, 2, "#acc3c6")
        self.box(x(MERGE_END) - 2, y + 49, 3, 49, GOLD)
        t(x(MERGE_END) + 10, y + 65, "Ramp ends", 14, INK, True)
        t(x(MERGE_END) + 10, y + 84, "Merge into 2", 14, INK, True)
        self.box(x(STOP_X), y, 4, 98, "#ff9890" if closed else MINT)
        self.box(x(LENGTH), y, 3, 49, TEAL)
        if split:
            self.box(x(BOUNDARY) - 1, y - 7, 2, 112, GOLD)
        for v in run.trial.frames[step]["vehicles"]:
            front = x(v["x"])
            width = SCALE * v["length"]
            left = front - width
            middle = y + 24 + (v["y"] - 24) * 49 / 24
            if v["target"] is not None:
                for lane in v["lanes"]:
                    row = y + 24 + (lane - 2) * 49
                    for delta in (-17, 14):
                        self.box(left - 2, row + delta, width + 4, 3, CYAN)
            color = {0: GOLD, 1: TRUCK}.get(v["slot"], PAPER)
            self.box(left, middle - 11, width, 22, color)
            self.box(front - 3, middle - 9, 2, 18, NAVY)
            owner = team.frames[step][v["slot"]].owner
            t(left + width / 2 - 1, middle, worker(owner), 14, NAVY, True, "center")

    def timeline(self, step):
        t = self.text
        title, detail = NOTES[self.study.payload(step)["phase"]]
        t(24, 556, title, 21, INK, True)
        t(24, 588, detail, 16, SLATE)
        t(24, 642, "Car 0    /    Transfer in three steps", 17, INK, True)
        t(788, 642, "Two workers", 14, SLATE, True, "e")
        for i, phase in enumerate(("before", "transfer", "receive")):
            n = self.study.holds[phase]
            xx = 24 + i * 259
            active = step == n
            self.box(xx, 669, 246, 131, NAVY if active else WASH)
            ink = PAPER if active else INK
            t(
                xx + 15,
                693,
                f"{phase.title()}    ·    {n}",
                16,
                MINT if active else TEAL,
                True,
            )
            if step >= n:
                r = self.study.split.frames[n][0]
                t(xx + 15, 730, f"Front    {r.x:.3f}", 15, ink)
                t(
                    xx + 15,
                    768,
                    f"Moved by {worker(r.executor)}    /    Owner {worker(r.owner)}",
                    15,
                    ink,
                    True,
                )
            else:
                t(xx + 15, 746, "Awaiting step", 15, ink)
        t(24, 840, "←  →   Step once       Space   Play or pause", 15, SLATE, True)
        t(787, 840, "Synthetic approach   ·   Map units", 14, SLATE, False, "e")

    def results(self, step):
        t = self.text
        self.box(LEFT, 132, W - LEFT, H - 132, WASH)
        t(837, 167, "Car 0    /    Live comparison", 20, INK, True)
        t(837, 202, self.study.two.trial.requests[0]["id"], 14, SLATE)
        for col, name in ((1111, "One worker"), (1242, "Two workers")):
            t(col, 247, name, 15, TEAL, True, "center")
        for i, label in enumerate(
            (
                "Moved by",
                "Owner after step",
                "Lane reservation",
                "Front position",
                "Trips finished",
            )
        ):
            yy = 287 + 39 * i
            if i % 2 == 0:
                self.box(828, yy - 19, 476, 38, PAPER)
            t(837, yy, label, 15, INK)
        for col, team, run in (
            (1111, self.study.single, self.study.one),
            (1242, self.study.split, self.study.two),
        ):
            row = team.frames[step].get(0)
            live = row is not None and row.owner is not None
            values = (
                worker(row.executor) if row else "—",
                worker(row.owner) if row else "—",
                " + ".join(map(str, row.lanes)) if live and row else "—",
                f"{row.x:.3f}" if live and row else "—",
                f"{run.trial.frames[step]['counts']['completed']} / {len(run.trial.requests)}",
            )
            for i, value in enumerate(values):
                t(col, 287 + i * 39, value, 16, INK, True, "center")
        self.box(LEFT, 485, W - LEFT, H - 485, NAVY)
        t(837, 522, "Full run    /    Five trips", 18, MINT, True)
        for i, name in enumerate(("Trip steps", "Elapsed time", "Peak process memory")):
            t(837, 566 + i * 36, name, 15, PAPER)
        for col, n, run in ((1111, 1, self.study.one), (1242, 2, self.study.two)):
            cost = self.study.metrics.get(n)
            travel = sum(o["travel"] or 0 for o in run.trial.outcomes.values())
            t(col, 566, f"{travel:,}", 15, PAPER, True, "center")
            t(
                col,
                602,
                f"{cost['elapsed_us'] / 1000:.1f} ms" if cost else "—",
                15,
                PAPER,
                True,
                "center",
            )
            t(
                col,
                638,
                f"{cost['peak_bytes'] / 1048576:.1f} MiB" if cost else "—",
                15,
                PAPER,
                True,
                "center",
            )
        t(837, 682, "One process per run. Workers move in order.", 15, PAPER)
        self.box(837, 714, 454, 1, SLATE)
        result = self.proof if self.proof is not None else self.study.result
        if result["passed"]:
            name = "Window replay" if self.proof is not None else "Committed records"
            t(
                837,
                757,
                f"{name}    ·    {result['matched']} / {result['total']} identical",
                17,
                MINT,
                True,
            )
            t(
                837,
                798,
                f"{len(self.study.transfers)} transfers    ·    One owner per active vehicle",
                15,
                PAPER,
            )
            t(837, 834, "Worker IDs and timings stay outside the replay.", 14, PAPER)
        elif first := result.get("first"):
            t(
                837,
                757,
                f"First difference    ·    Step {first.get('step', first.get('tick'))}",
                17,
                GOLD,
                True,
            )
            t(837, 798, str(first["field"])[:54], 14, PAPER)
        else:
            t(837, 757, "Could not verify the comparison", 17, GOLD, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    study = Study()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    HandoffWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
