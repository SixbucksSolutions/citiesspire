"""Drive a single passing intervention alongside the same five-trip control."""

import argparse
import tkinter as tk

from choice_flow import MERGE_END
from comparison_window import GOLD, WASH, ComparisonWindow, H, W
from loop_flow import LENGTH, OPEN_STEP, STOP_X
from passing_playback import Playback
from passing_study import Study, vehicle
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL

LEFT = 813
CAR = "#ffce68"
TRUCK = "#99deff"
CORAL = "#ff9684"
RUST = "#832f1a"
SCALE = 1.46
STOPS = (
    ("start", "Start"),
    ("queue", "Queue"),
    ("merge", "Merged"),
    ("ready", "Before"),
    ("claim", "Claim"),
    ("dual", "Both lanes"),
    ("release", "Release"),
    ("brake", "Braking"),
    ("alongside", "Alongside"),
    ("exit", "Car exit"),
    ("final", "Final"),
)


def x(pos):
    return 128 + SCALE * pos


def brake_events(run):
    return [
        (f["step"], e["slot"])
        for f in run.trial.frames
        for e in f["events"]
        if e["event"] == "brake"
    ]


def message(study, step):
    """Narrate this fixed case. All stops come from the model."""
    phase = study.payload(step)["phase"]
    if not study.result["passed"]:
        return (
            "Comparison failed",
            "Inspect the first difference before interpreting the result.",
        )
    if not study.enabled:
        return (
            "Both runs require car 0 to stay behind the truck.",
            "Choose Allow pass above to give only car 0 permission. Both runs restart.",
        )
    if phase == "final":
        e = study.effects
        return (
            f"Car 0 saved {e['focus_saved']} steps. The others saved {e['others_saved']} together.",
            "The truck’s trip stayed the same. Check replay to verify the saved run.",
        )
    if phase == "brake":
        slot = next(slot for t, slot in brake_events(study.current) if t == step)
        return (
            f"Car {slot} brakes as it closes on the truck.",
            "The first extra brake event appears in the lower timeline.",
        )
    return {
        "start": (
            "Can one driver save time by passing?",
            "Press Play to follow car 0 in both runs. Only the lower run permits the pass.",
        ),
        "queue": (
            "The same queue forms in both runs.",
            "Car 0 has stopped mid-merge. It still holds ramp 3 and lane 2.",
        ),
        "merge": (
            "The mandatory merge is complete.",
            "Car 0 follows truck 1 in lane 2. Its cooldown starts when its rear clears.",
        ),
        "ready": (
            "One step before the decision",
            "Car 0 has room on the left. The cooldown still holds it behind the truck.",
        ),
        "claim": (
            "Car 0 claims lane 1 in the lower run.",
            "It still occupies lane 2. The following car cannot use the opening yet.",
        ),
        "dual": (
            "One car occupies two lanes.",
            "The cyan brackets mark both reservations as the car moves across.",
        ),
        "release": (
            "The rear clears lane 2.",
            "Car 2 can now move up behind the truck. Car 0 has yet to overtake it.",
        ),
        "alongside": (
            "The gold car’s front has pulled ahead.",
            "Its rear is still beside the truck. The upper car remains behind.",
        ),
        "exit": (
            "The passing car clears the exit.",
            f"The same driver in the upper run exits at step {study.base.exits[0]}.",
        ),
        "motion": (
            "Watch the gap behind the truck.",
            "The marks below record when a driver starts braking.",
        ),
    }[phase]


class PassingWindow(ComparisonWindow):
    def __init__(self, root, *, studies=None, directory=None):
        self.studies = studies if studies is not None else build_studies(42)
        self.events = {
            run: brake_events(run)
            for s in self.studies.values()
            for run in (s.base, s.current)
        }
        super().__init__(root, "Passing", self.studies[False], Playback, directory)

    def select(self, enabled):
        if enabled == self.study.enabled:
            return
        self.cancel()
        self.proof = None
        self.study = self.studies[enabled]
        self.p.select(self.study)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        step = self.p.step
        on = self.study.enabled
        self.button(20, 80, 126, "Keep lane", lambda: self.select(False), active=not on)
        self.button(154, 80, 126, "Allow pass", lambda: self.select(True), active=on)
        for i, (name, label) in enumerate(STOPS):
            at = 0 if name == "start" else self.study.holds.get(name)
            if at is not None:
                self.button(
                    295 + i * 92,
                    80,
                    86,
                    label,
                    lambda t=at: self.seek(t),
                    active=step == at,
                )
        if not on:
            self.text(
                842,
                98,
                "Select Allow pass to inspect the maneuver",
                15,
                SLATE,
                True,
                "center",
            )
        self.legend()
        self.road(218, self.study.base, "Keep lane", step)
        self.road(399, self.study.current, "Allow pass" if on else "Keep lane", step)
        self.timeline(step)
        self.summary(step)

    def legend(self):
        self.box(24, 147, 765, 45, NAVY)
        for xx, color, title in (
            (40, CAR, "Car 0"),
            (166, TRUCK, "Truck 1"),
            (305, CYAN, "Lane held"),
            (465, CORAL, "Brake start"),
            (637, PAPER, "Followers"),
        ):
            self.box(xx, 163, 21, 13, color)
            self.text(xx + 31, 169, title, 15, PAPER, True)

    def road(self, top, run, name, step):
        frame = run.trial.at(step)
        closed = step < OPEN_STEP
        t = self.text
        t(24, top, name, 18, TEAL, True)
        t(201, top, "Gate closed" if closed else "Gate open", 14, SLATE, True)
        car = vehicle(frame)
        if car:
            status = (
                "Car 0    /    "
                + ("Lanes " if len(car["lanes"]) > 1 else "Lane ")
                + " + ".join(map(str, car["lanes"]))
            )
        else:
            status = (
                f"Car 0 exited at {run.exits[0]}"
                if step >= run.exits[0]
                else "Car 0 pending"
            )
        t(414, top, status, 15, INK, True)
        t(x(LENGTH), top, "Exit", 14, SLATE, True, "center")
        y = top + 21
        h = 43
        self.box(24, y, 765, h * 3, SOFT)
        self.box(24, y, 62, h * 3, NAVY)
        for i, label in enumerate(("Pass 1", "Lane 2", "Ramp 3")):
            t(55, y + i * h + h / 2, label, 14, PAPER, True, "center")
            end = MERGE_END if i == 2 else LENGTH
            self.box(86, y + i * h, x(end) - 86, h, "#294756" if i == 1 else "#213c4a")
            if i:
                for xx in range(92, int(x(end)) - 15, 32):
                    self.box(xx, y + i * h - 1, 17, 2, "#afc7cf")
        self.box(x(MERGE_END) - 2, y + h * 2, 3, h, GOLD)
        t(x(MERGE_END) + 10, y + 98, "Ramp ends", 14, INK, True)
        t(x(MERGE_END) + 10, y + 117, "Merge into 2", 14, INK, True)
        self.box(x(LENGTH), y, 3, h * 2, TEAL)
        self.box(x(STOP_X), y, 3, h * 3, CORAL if closed else MINT)
        starts = (
            {e["slot"] for e in frame["events"] if e["event"] == "brake"}
            if step <= run.end
            else set()
        )
        for v in frame["vehicles"]:
            width = SCALE * v["length"]
            left = x(v["x"]) - width
            cy = y + h / 2 + v["y"] * h / 24
            if v["target"] is not None:
                for lane in v["lanes"]:
                    center = y + (lane - 0.5) * h
                    for delta in (-17, 14):
                        self.box(left - 2, center + delta, width + 4, 3, CYAN)
            color = {0: CAR, 1: TRUCK}.get(v["slot"], PAPER)
            if v["slot"] in starts:
                self.box(left - 3, cy - 14, width + 6, 28, CORAL)
            self.box(left, cy - 10, width, 20, color)
            self.box(left + width - 4, cy - 8, 3, 16, NAVY)
            t(left + width / 2 - 1, cy, str(v["slot"]), 13, NAVY, True, "center")

    def timeline(self, step):
        title, detail = message(self.study, step)
        self.text(24, 604, title, 20, INK, True)
        self.text(24, 638, detail, 15, SLATE)
        self.box(24, 678, 765, 141, NAVY)
        self.text(40, 703, "Brake starts", 16, PAPER, True)
        self.text(763, 703, f"Step 0   –   {self.study.end}", 14, MINT, True, "e")

        def pixel(n):
            return 141 + n / self.study.end * 556

        for i, run in enumerate((self.study.base, self.study.current)):
            y = 749 + i * 41
            self.text(40, y, "Reference" if i == 0 else "Selected", 14, PAPER, True)
            self.box(141, y - 2, 556, 4, "#597786")
            self.box(141, y - 2, pixel(step) - 141, 4, MINT)
            for n, _ in self.events[run]:
                if n <= step:
                    self.box(pixel(n) - 2, y - 11, 4, 22, CORAL)
            self.text(
                765,
                y,
                str(run.trial.at(step)["counts"]["braking"]),
                17,
                PAPER,
                True,
                "e",
            )
        self.text(
            24, 847, "←  →   Step once       Space   Play or pause", 14, SLATE, True
        )
        self.text(
            789, 847, "Synthetic traffic   ·   Movement steps", 14, SLATE, False, "e"
        )

    def summary(self, step):
        s = self.study
        e = s.effects
        t = self.text
        self.box(LEFT, 132, W - LEFT, H - 132, WASH)
        t(836, 168, "Live traffic", 20, INK, True)
        t(1291, 168, f"Step {step}", 15, SLATE, True, "e")
        for col, run in ((1105, s.base), (1242, s.current)):
            t(
                col,
                209,
                "Allow pass" if run.allow_pass else "Keep lane",
                15,
                TEAL,
                True,
                "center",
            )
            counts = run.trial.at(step)["counts"]
            for i, key in enumerate(("completed", "queued", "optional")):
                t(col, 245 + i * 33, str(counts[key]), 16, INK, True, "center")
        for i, label in enumerate(("Arrived", "Queued", "Optional moves")):
            t(837, 245 + i * 33, label, 15, INK)
        self.box(832, 339, 457, 1, "#bed2ca")
        t(836, 373, "Full-run comparison", 19, INK, True)
        t(1292, 373, f"{e['paired']} paired", 15, TEAL, True, "e")
        for xx, label in (
            (878, "Driver"),
            (983, "Base"),
            (1075, "Plan"),
            (1166, "Saved"),
            (1252, "Brakes"),
        ):
            t(xx, 412, label, 14, SLATE, True, "center")
        for i, row in enumerate(e["trips"]):
            y = 448 + i * 37
            if i % 2 == 0:
                self.box(828, y - 18, 474, 36, "#ffedbe" if i == 0 else PAPER)
            slot = row["slot"]
            t(839, y, ("Truck " if slot == 1 else "Car ") + str(slot), 15, INK, True)
            for col, key in ((983, "base_time"), (1075, "time"), (1166, "saved")):
                value = row[key]
                text = (
                    "—"
                    if value is None
                    else f"{value:+d}"
                    if key == "saved" and value
                    else str(value)
                )
                t(col, y, text, 16, INK, True, "center")
            t(
                1252,
                y,
                f"{row['base_brakes']} → {row['brakes']}",
                15,
                RUST if row["brakes"] > row["base_brakes"] else INK,
                True,
                "center",
            )
        t(837, 643, "Times include waiting. Brakes count new events.", 14, SLATE)
        self.box(LEFT, 670, W - LEFT, H - 670, NAVY)
        t(837, 710, f"{e['net_saved']:+d} trip steps saved", 21, MINT, True)
        t(
            1293,
            710,
            f"{s.base.trial.at(s.end)['counts']['braking']} → {s.current.trial.at(s.end)['counts']['braking']} brakes",
            16,
            GOLD,
            True,
            "e",
        )
        t(
            837,
            747,
            f"Car 0    {e['focus_saved']:+d}      /      Others    {e['others_saved']:+d}",
            16,
            PAPER,
        )
        self.box(837, 775, 451, 1, SLATE)
        result = self.proof if self.proof is not None else s.result
        if result["passed"]:
            label = (
                "Window replay" if self.proof is not None else "Python and Rust lookups"
            )
            t(
                837,
                804,
                f"{label}    ·    {result['matched']} / {result['total']} records",
                16,
                MINT,
                True,
            )
            t(
                837,
                840,
                f"{s.result['matched_queries']:,} matching leader queries across both runs",
                14,
                PAPER,
            )
        elif first := result.get("first"):
            t(
                837,
                804,
                f"First difference    ·    Step {first.get('step', first.get('tick'))}",
                16,
                GOLD,
                True,
            )
            t(837, 840, str(first["field"])[:54], 14, PAPER)
        else:
            t(837, 805, "Could not verify replay", 17, GOLD, True)


def build_studies(seed):
    return {enabled: Study(seed, enabled=enabled) for enabled in (False, True)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    studies = build_studies(args.seed)
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    PassingWindow(root, studies=studies)
    root.mainloop()


if __name__ == "__main__":
    main()
