"""Portable traffic cases. Load input-only files and inspect two exact replays."""

import argparse
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from textwrap import shorten

from demo_window import fit_demo
from fixture_format import CASES, SEED
from fixture_lab import Suite, changed
from fixture_playback import Playback
from playtest_watch import start_for_window
from record_fields import first_field
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SOFT, TEAL, ReportCanvas

W, H = 1320, 874
WASH = "#eff3ed"
SLATE = "#304e59"
GOLD = "#ffcf78"
RED = "#8a321a"
LABELS = {
    "queue": "Queue",
    "merge": "Merge",
    "lane_choice": "Lane choice",
    "diversion": "Diversion",
}
SUBJECTS = {
    "queue": "When does the freeway open?",
    "merge": "Which lane does car #2 enter?",
    "lane_choice": "How much time must driver #0 expect to save?",
    "diversion": "When does the driver learn of the closure?",
}
EXPLANATIONS = {
    "queue": "Change when crews open the freeway. Watch for the first change in the road network.",
    "merge": "Change the entry lane of a later arrival. The opening setup records the new plan immediately.",
    "lane_choice": "Raise #0’s threshold in steps. Check when the first optional pass disappears.",
    "diversion": "Delay the report beyond the fork. The warning changes before the vehicle moves differently.",
}


def fmt(value):
    return "absent" if value is None else shorten(str(value), width=34, placeholder="…")


def field_lines(label):
    """Split long field paths between object names, including full vehicle IDs."""
    if len(label) <= 49:
        return [label]
    left, _, right = label.partition("vehicle_")
    if right:
        return [left, "vehicle_" + right]
    return [label[:47], label[47:]]


def intervention(doc):
    diff = first_field(doc, changed(doc))
    if diff is None:
        raise ValueError("Missing intervention")
    return diff


class FixtureWindow(ReportCanvas):
    def __init__(self, root, *, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Reference lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.suite = Suite()
        self.p = Playback(SEED, directory)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.proof = None
        self.delta = None
        self.error = False
        self.reader = start_for_window(self.p.trace, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.present("queue", "inspect")

    def close(self):
        self.p.close()
        self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def present(self, case, proof):
        if self.future is not None:
            return
        if proof != "change":
            self.delta = None
        data = dict(self.proof or {})
        if self.delta:
            first = self.delta["first"]
            data.update(
                changed=self.delta["changed"],
                before_value=self.delta["before"],
                after_value=self.delta["after"],
                first_record=first["record"],
                tick=first["tick"],
            )
        if self.error:
            data["passed"] = False
        self.p.show(case, proof, data)
        self.draw()

    def start(self, change):
        if self.future is not None:
            return
        self.error = False
        self.delta = None
        if change:
            self.future = self.pool.submit(self.suite.intervene, self.p.case)
        else:
            self.proof = None
            self.future = self.pool.submit(self.suite.replay)
        self.draw()
        self.root.after(55, self.poll, change)

    def poll(self, change):
        active = self.future
        if active is None:
            return
        if not active.done():
            self.root.after(55, self.poll, change)
            return
        self.future = None
        try:
            if change:
                self.delta = active.result()
                if not self.delta["changed"]:
                    self.error = True
                    self.delta = None
            else:
                self.proof = active.result()
                self.error = not self.proof["passed"]
        except ValueError, OSError, RuntimeError:
            self.error = True
        self.present(self.p.case, "change" if change else "replay")

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(213, 31, "Reference lab", 18, MINT)
        self.text(394, 32, "Traffic inputs v1    /    Seed 42", 15, PAPER)
        if self.future is not None:
            self.text(
                1284,
                32,
                "Replaying the input files…"
                if not self.proof
                else "Running the changed case…",
                17,
                GOLD,
                True,
                "e",
            )
        else:
            self.button(
                785,
                14,
                169,
                "Replay twice",
                lambda: self.start(False),
                active=not self.proof or self.error,
                dark=True,
            )
            if self.proof and self.proof["passed"]:
                self.button(
                    966,
                    14,
                    176,
                    "Change input",
                    lambda: self.start(True),
                    active=not self.delta,
                    dark=True,
                )
            if self.delta:
                self.button(
                    1154,
                    14,
                    140,
                    "Restore",
                    lambda: self.present(self.p.case, "restore"),
                    active=True,
                    dark=True,
                )
        self.box(0, 64, W, 68, WASH)
        for i, key in enumerate(CASES):
            self.button(
                22 + i * 167,
                80,
                155,
                LABELS[key],
                lambda key=key: self.present(key, "inspect"),
                active=key == self.p.case,
            )
        self.text(
            1290,
            96,
            "Input files only    /    Recorded answers stay separate",
            15,
            SLATE,
            True,
            "e",
        )
        self.cases()
        self.detail()
        self.outcome()
        if self.future is not None:
            self.buttons.clear()

    def cases(self):
        self.text(24, 169, "Can we reproduce every recorded turn?", 22, INK, True)
        self.text(803, 169, "Two fresh runs per case", 15, TEAL, True, "e")
        self.box(22, 199, 783, 34, NAVY)
        for x, label in (
            (38, "Case"),
            (223, "Trips"),
            (350, "Run 1"),
            (477, "Run 2"),
            (606, "Original bytes"),
        ):
            self.text(x, 215, label, 14, PAPER, True)
        for i, key in enumerate(CASES):
            y = 233 + 55 * i
            selected = self.p.case == key
            self.box(22, y, 783, 54, SOFT if selected else WASH if not i % 2 else PAPER)
            if selected:
                self.box(22, y, 4, 54, TEAL)
            body = self.suite.docs[key]["body"]
            requests = body["inputs"].get("requests") or body["creation"]["requests"]
            self.text(38, y + 26, LABELS[key], 16, TEAL if selected else INK, True)
            self.text(223, y + 26, f"{len(requests)}", 16, INK, True)
            result = self.proof["results"][key] if self.proof else None
            self.text(350, y + 26, f"{result['records']:,}" if result else "—", 16, INK)
            self.text(
                477,
                y + 26,
                f"{result['matched']:,}"
                if result and result["first"] is None
                else "Diff"
                if result
                else "—",
                16,
                INK,
            )
            self.text(
                606,
                y + 26,
                "Match"
                if result and result["passed"]
                else "Mismatch"
                if result
                else "Not checked",
                16,
                TEAL if result and result["passed"] else RED if result else SLATE,
                True,
            )
        self.text(
            24,
            477,
            "Run columns show record counts. The last column checks the accepted size and SHA-256.",
            14,
            SLATE,
        )
        self.box(22, 501, 783, 1, SOFT)
        self.text(24, 536, SUBJECTS[self.p.case], 20, INK, True)
        key, before, after = intervention(self.suite.docs[self.p.case])
        self.text(24, 577, key, 16, TEAL, True)
        for i, (name, value) in enumerate(
            (("Original input", before), ("Private copy", after))
        ):
            left = 24 + 395 * i
            self.box(left, 606, 382, 90, SOFT if i == 0 else "#ffefd0")
            self.text(left + 18, 628, name, 15, SLATE, True)
            self.text(left + 18, 667, str(value), 24, INK, True)
        self.text(24, 731, EXPLANATIONS[self.p.case], 15, INK)
        self.text(
            24,
            776,
            "Each case has one supported input change. The stored files stay intact.",
            15,
            SLATE,
        )
        self.box(23, 806, 780, 1, SOFT)
        msg = "Click Replay twice to verify the unchanged inputs."
        if self.future is not None:
            msg = "Waiting for the headless simulator…"
        elif self.error:
            msg = "Verification failed. Check the headless report before continuing."
        elif self.delta:
            msg = "Restore returns to the verified replay."
        elif self.proof:
            msg = "Select a case, then click Change input to find the first difference."
        self.text(24, 839, msg, 16, RED if self.error else TEAL, True)

    def detail(self):
        name = self.p.case
        body = self.suite.docs[name]["body"]
        self.box(830, 132, 490, 325, WASH)
        self.text(854, 169, f"{LABELS[name]}   /   Input contract", 20, INK, True)
        self.text(854, 211, f"{name}.json", 16, TEAL, True)
        self.text(854, 249, f"World    {body['creation']['world']}", 15, INK)
        self.text(854, 280, f"Model    {body['inputs']['model']}", 15, INK)
        self.text(854, 311, "Stable vehicle keys    /    Departure slots", 15, INK)
        self.text(
            854,
            342,
            f"{len(body['order'])} ordered stages    /    12 substeps per tick",
            15,
            INK,
        )
        self.text(854, 384, "First stage", 14, SLATE, True)
        self.text(
            854, 414, shorten(body["order"][0], width=52, placeholder="…"), 15, INK
        )

    def outcome(self):
        self.box(830, 457, 490, 417, NAVY)
        x = 854
        if self.error:
            self.text(x, 497, "Review needed", 22, GOLD, True)
            self.text(x, 548, "The comparison did not pass.", 16, PAPER)
        elif self.delta:
            self.text(x, 492, "First difference   /   Private copy", 20, GOLD, True)
            for i, (label, data) in enumerate(
                (
                    ("Recorded field", self.delta["first"]),
                    ("Model state", self.delta["state_change"]),
                )
            ):
                y = 539 + 152 * i
                unit = "step" if self.p.case in ("merge", "lane_choice") else "tick"
                self.text(
                    x,
                    y,
                    f"{label}    ·    Record {data['record']}    ·    {unit} {data['tick']}",
                    15,
                    MINT,
                    True,
                )
                for j, line in enumerate(field_lines(data["field"])):
                    self.text(x, y + 31 + 22 * j, line, 14, PAPER)
                self.text(
                    x,
                    y + 88,
                    f"{fmt(data['before'])}   →   {fmt(data['after'])}",
                    15,
                    PAPER,
                    True,
                )
            self.text(
                x, 839, "Only the copy changed. The original stays verified.", 15, MINT
            )
        elif self.proof:
            data = self.proof
            self.text(x, 499, "Original runs agree", 22, MINT, True)
            self.text(
                x, 558, f"{data['matched']:,} / {data['total']:,}", 36, PAPER, True
            )
            self.text(x, 608, "Records matched across four pairs", 16, PAPER)
            self.text(
                x,
                662,
                f"{data['runs']} headless runs    ·    All four digests match",
                15,
                MINT,
            )
            self.text(x, 716, "Changing a single input reruns that case.", 15, PAPER)
            self.text(x, 753, "Compare setup changes with the first step", 15, PAPER)
            self.text(x, 779, "where the traffic state actually differs.", 15, PAPER)
        else:
            self.text(x, 499, "Four starting conditions", 22, MINT, True)
            for i, label in enumerate(
                (
                    "Load the seed, paths and requests.",
                    "Run the current model twice from the files.",
                    "Compare every committed byte.",
                    "Check both against the accepted stream digest.",
                )
            ):
                self.text(x, 565 + i * 56, f"{i + 1}   /   {label}", 15, PAPER)
            self.text(
                x,
                826,
                "No expected traffic records enter the simulation.",
                15,
                GOLD,
                True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    FixtureWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
