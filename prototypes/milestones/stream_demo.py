"""View bounded previews and first-difference evidence from native traffic runs."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL
from stream_playback import Playback
from stream_study import Study
from stream_telemetry import CASES, LABELS

ASPHALT = "#263f4c"
PALE = "#aad5e5"
STOP = "#ffb39b"


def memory(amount):
    return "Unavailable" if amount is None else f"{amount / (1 << 20):.2f} MiB"


def focus(sample):
    return next((v for v in sample["east"]["vehicles"] if v["slot"] == 0), None)


def description(phase):
    return {
        "start": "Each wave sends five vehicles down each of two independent approaches.",
        "queue": "The closed gate holds five eastbound vehicles. Car 0 occupies two lanes.",
        "halfway": "New wave, new IDs. Previous vehicles have cleared both approaches.",
        "before": "The gate is still closed in both runs. Five eastbound vehicles are stopped.",
        "gate": "The gate opens on both runs. Look at car 0’s speed and the queue.",
        "after": "Traffic is accelerating in both runs. The same drivers keep the same IDs.",
        "reserve": "Car 0 holds lanes 2 and 1 while passing the slower truck.",
        "release": "Car 0 has cleared lane 2. Its only remaining claim is lane 1.",
        "final": "Every wave drained. Select Delay gate to change one command in the longer run.",
    }[phase]


class StreamWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "Long replay", study or Study(), Playback, directory)

    def select(self, mode):
        self.cancel()
        self.proof = None
        self.p.select(mode)
        if mode == "delayed":
            self.p.seek(self.study.holds["before"])
        self.draw()

    def refresh(self):
        # A jump to the next saved observation, never interpolated motion.
        self.draw()
        if self.p.running:
            self.timer = self.root.after(900 // self.p.speed, self.advance)

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        c = self.study.current
        for i, (mode, title) in enumerate(CASES.items()):
            self.button(
                24 + 156 * i,
                80,
                144,
                title,
                lambda m=mode: self.select(m),
                active=mode == c.mode,
            )
        self.button(492, 80, 124, "Restore", lambda: self.select("double"))
        self.text(
            648,
            98,
            "Play jumps to the next saved step. All intervening turns are checked.",
            16,
            INK,
            True,
        )
        for i, (key, at) in enumerate(self.study.holds.items()):
            self.button(
                24 + i * 142,
                143,
                133,
                LABELS[key],
                lambda step=at: self.seek(step),
                active=at == self.p.step,
            )
        if c.first:
            self.text(
                780,
                161,
                "East gate opens one step later in the two-worker run.",
                16,
                TEAL,
                True,
            )
        selected = self.p.current
        disputed = c.pair and self.p.step == c.end
        reference = c.pair[0]["state"]["sample"] if disputed else selected
        self.text(24, 214, "Eastbound approach", 21, INK, True)
        self.text(
            870,
            214,
            f"Wave {selected['wave'] + 1} of {c.waves}   ·   Local step {selected['local_step']}",
            16,
            SLATE,
            True,
            "e",
        )
        self.road(240, "A    One worker", reference)
        self.road(424, "B    Two workers", selected)
        self.details(reference, selected)
        self.measurements()
        self.verification()

    def road(self, y, title, sample):
        def x(station):
            return 142 + 1.68 * station

        east = sample["east"]
        gate = east["gate_open"]
        self.box(24, y, 846, 170, NAVY)
        self.text(44, y + 24, title, 18, PAPER, True)
        self.text(
            280,
            y + 24,
            "Gate open" if gate else "Gate closed",
            16,
            CYAN if gate else STOP,
            True,
        )
        self.text(498, y + 24, f"Queued   {east['counts']['queued']}", 16, PAPER, True)
        self.text(
            847,
            y + 24,
            f"Finished   {east['counts']['completed']} / 5",
            16,
            PAPER,
            True,
            "e",
        )
        # A light strip marks where a maneuver can start, subject to a gap.
        # Car 0 needs 72 units for the move and 14 for its rear to clear.
        for lane, label in enumerate(("L_E1 →", "L_E2 →", "Ramp 3"), 1):
            cy = y + 63 + 35 * (lane - 1)
            self.text(44, cy, label, 14, PAPER, True)
            end = 350 if lane == 3 else 420
            self.box(x(0), cy - 16, x(end) - x(0), 32, ASPHALT)
        for top, start, end in (
            (y + 63, 0, 420 - 72 - 14),
            (y + 98, 55, 350 - 72 - 14 - 7),
        ):
            self.box(x(start), top + 12, x(end) - x(start), 11, "#528685")
            for pos in (170, 216):
                self.view.create_line(
                    self.px(x(pos) - 5),
                    self.px(top + 22),
                    self.px(x(pos) + 5),
                    self.px(top + 13),
                    width=max(1, self.px(2)),
                    fill=PAPER,
                    arrow="last",
                    arrowshape=(self.px(5), self.px(6), self.px(3)),
                )
        self.box(x(350), y + 117, 3, 32, GOLD)
        self.text(744, y + 133, "Merge into 2", 14, PAPER, True)
        self.box(x(125) - 2, y + 82, 4, 68, CYAN if gate else STOP)
        for row in east["vehicles"]:
            front = x(row["x"])
            width = row["length"] * 1.68
            cy = y + 63 + row["y"] * 35 / 24
            if row["target"] is not None:
                for n in row["lanes"]:
                    for delta in (-14, 12):
                        self.box(
                            front - width - 2,
                            y + 63 + 35 * (n - 1) + delta,
                            width + 4,
                            2,
                            CYAN,
                        )
            tint = (
                GOLD if row["slot"] == 0 else PALE if row["kind"] == "truck" else PAPER
            )
            self.box(front - width, cy - 10, width, 20, tint)
            self.text(front - width / 2, cy, str(row["slot"]), 13, NAVY, True, "center")

    def details(self, a, b):
        case = self.study.current
        active = case.first and self.p.complete
        self.box(24, 612, 846, 240, WASH)
        phase = self.study.payload(self.p.step)["phase"]
        if active:
            info = case.first
            heading = f"First difference at step {info['tick']:,}   ·   {len(info['vehicle_ids'])} vehicles changed"
            caption = f"{info['field']}    {info['expected']}  →  {info['actual']}"
        else:
            heading = description(phase)
            caption = f"City tick {a['city_tick']:,}     ·     Substep {a['substep']}     ·     Gold car 0     ·     Cyan lane reservations"
        self.text(44, 643, heading, 17, INK, True)
        self.text(44, 678, caption, 16, SLATE)
        left, right = focus(a), focus(b)
        if left and right:
            self.text(44, 718, "Car 0 speed", 16, TEAL, True)
            self.text(
                194,
                718,
                f"A   {left['speed']:.7f}       B   {right['speed']:.7f}    map units / step",
                16,
                INK,
                True,
            )
            self.text(44, 754, left["id"], 15, INK)
        else:
            self.text(44, 718, "No car 0 on the road at this step.", 16, TEAL, True)
            self.text(
                44, 754, "Vehicle IDs include direction, wave and slot.", 15, SLATE
            )
        self.text(
            44,
            795,
            "← / →   Previous or next snapshot       ·       Space   Play or pause",
            15,
            SLATE,
        )
        self.text(
            44,
            828,
            "Shaded strips show room to start a move. Car 0 still needs a safe gap.",
            14,
            SLATE,
        )

    def measurements(self):
        self.box(890, 194, 406, 330, WASH)
        self.text(910, 222, "Memory at double length", 21, INK, True)
        self.text(910, 252, "Fresh process per comparison", 15, SLATE)
        for j, (key, title) in enumerate((("short", "Short"), ("double", "Double"))):
            r = self.study.cases[key].report
            col = 1131 + j * 139
            self.text(col, 289, title, 16, TEAL, True, "e")
            for i, value in enumerate(
                (
                    f"{r['comparison']['total']:,}",
                    f"{r['comparison']['bytes'] / (1 << 20):.2f} MiB",
                    memory(r["peak_bytes"]),
                    str(r["preview_rows"]),
                    f"{r['cost_ns']['compare'] / 1e6:.2f} ms",
                )
            ):
                self.text(col, 326 + i * 36, value, 16, INK, True, "e")
        for i, caption in enumerate(
            ("Turns", "Per stream", "Peak RAM", "Kept steps", "Byte check")
        ):
            self.text(910, 326 + i * 36, caption, 16, INK)
        self.text(910, 500, "RAM includes both runs and the comparison.", 15, SLATE)

    def verification(self):
        c = self.study.current
        result = c.result
        self.box(890, 539, 406, 313, NAVY)
        self.text(910, 569, "Full native comparison", 19, PAPER, True)
        if c.first:
            self.text(910, 606, f"Stopped at step {c.first['tick']:,}", 21, STOP, True)
            self.text(910, 643, f"{result['matched']:,} prior turns matched", 16, PAPER)
            self.text(
                910, 674, "First differing pair saved  ·  Tail unchecked", 15, GOLD
            )
        else:
            self.text(
                910,
                606,
                f"{result['matched']:,} / {result['total']:,} match",
                22,
                CYAN,
                True,
            )
            self.text(
                910, 643, f"{c.waves * 10:,} trips finished in each run", 16, PAPER
            )
            self.text(910, 674, "All bytes checked, including line endings.", 15, PAPER)
        self.box(910, 700, 366, 1, SLATE)
        self.text(910, 731, "Replay verification", 18, PAPER, True)
        if self.proof is None:
            status = "Use Check replay for a fresh comparison."
        elif self.proof.get("reproduced"):
            status = (
                "First difference reproduced."
                if c.first
                else "Full comparison reproduced."
            )
        else:
            status = "Verification failed or unavailable."
        self.text(910, 768, status, 16, PAPER)
        self.text(
            910, 814, f"Window saves {len(c.rows)} snapshots for inspection.", 15, PALE
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--waves", type=int, default=16)
    args = parser.parse_args()
    study = Study(seed=args.seed, waves=args.waves)
    root = tk.Tk()
    StreamWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
