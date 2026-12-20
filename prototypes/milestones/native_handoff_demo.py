"""Watch two Rust workers exchange a live car and both of its lane claims."""

import argparse
import tkinter as tk

from busy_demo import TABS, lane_text, worker
from comparison_window import GOLD, WASH, ComparisonWindow
from native_handoff_playback import Playback
from native_handoff_study import Study, receipts
from replay_demo import CYAN, INK, NAVY, PAPER
from report_canvas import SLATE, TEAL
from weave_demo import ORIGIN, SCALE, project
from weave_flow import LENGTH, MERGE_END

BLUE = "#aedbff"
VIOLET = "#decdff"
ROAD = "#294958"
ZONE = "#508481"
CORAL = "#ffb39b"
PALE = "#b8d6df"
LEFT = 142
ZOOM = 1.05
PITCH = 34


def point(x, lateral, top):
    u, v = project(x, lateral)
    return LEFT + (u - ORIGIN) * ZOOM / SCALE, top + v * PITCH / (24 * SCALE)


def message(data):
    car = f"Car {data['slot']}"
    return {
        "start": f"{car} will change lanes while worker A is responsible for it.",
        "peak": f"{data['offmap']} vehicles are waiting to enter. The split is still at 420 in both runs.",
        "reserve": f"{car} holds lanes {lane_text(data['held'])}. Both claims belong to A.",
        "before": f"A still owns {car.lower()} in both runs. The boundary moves at the next commit.",
        "transfer": f"A moved {car.lower()}. B inherits both lanes in the lower run with {data['moved'] - 1} other vehicles.",
        "receive": f"B now moves {car.lower()} with the same ID and both lane claims.",
        "release": f"{car} clears its original lane. Only lane 2 remains held.",
        "exit": f"{car} has cleared the exit. It no longer has an owner or a lane claim.",
        "final": "All 30 trips finished in all three runs. No vehicles or claims remain.",
    }.get(
        data["phase"],
        f"Follow {car.lower()} in both runs. Letters show the owner at commit.",
    )


class NativeHandoffWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(root, "Rust handoff", study or Study(), Playback, directory)

    def select(self, slot):
        self.cancel()
        self.p.select(slot)
        self.draw()

    def test_loss(self):
        self.cancel()
        self.p.test_loss()
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        s = self.study
        for i, title in enumerate(TABS):
            step = 0 if title == "Start" else s.holds[title.lower()]
            self.button(
                24 + i * 142,
                80,
                132,
                title,
                lambda step=step: self.seek(step),
                active=self.p.step == step,
            )
        for i, slot in enumerate((0, 3)):
            self.button(
                24 + i * 118,
                143,
                108,
                f"Car {slot}",
                lambda k=slot: self.select(k),
                active=s.slot == slot,
            )
        for x, tint, text in (
            (288, GOLD, "Selected"),
            (427, BLUE, "Owner A"),
            (556, VIOLET, "Owner B"),
            (687, CYAN, "Held lanes"),
        ):
            self.box(x, 152, 23, 17, NAVY)
            self.box(x + 3, 155, 17, 11, tint)
            self.text(x + 33, 160, text, 15, INK, True)
        self.button(
            936, 143, 168, "Test loss", self.test_loss, active=s.fault is not None
        )
        self.button(
            1117,
            143,
            179,
            "Restore",
            lambda: self.seek(self.p.step),
            active=s.fault is None,
        )
        data = s.payload(self.p.step)
        self.road(195, "fixed", data)
        self.road(415, "shifted", data)
        self.focus(data)
        self.evidence(data)
        self.timeline(data)

    def line(self, points, color, width):
        self.view.create_line(
            *(self.px(v) for xy in points for v in xy),
            width=max(1, self.px(width)),
            fill=color,
        )

    def road(self, top, policy, data):
        s = self.study
        step = self.p.step
        frame = s.frame(policy, step)
        boundary = frame["boundary"]
        owners = receipts(frame)
        fixed = policy == "fixed"
        a, b = (
            (data["fixed_a"], data["fixed_b"])
            if fixed
            else (data["load_a"], data["load_b"])
        )
        self.box(24, top, 862, 208, NAVY)
        self.text(
            43,
            top + 23,
            "Fixed boundary" if fixed else "Moving boundary",
            18,
            PAPER,
            True,
        )
        self.text(
            859,
            top + 23,
            f"Live vehicles      A   {a}      B   {b}",
            16,
            PAPER,
            True,
            "e",
        )
        y = top + 67

        def xy(station, lane):
            return point(station, (lane - 1) * 24, y)

        # The exit geometry is the same as Exit lab. Worker assignments
        # affect only the divider and owner markings, never vehicle positions.
        for n, end in ((1, LENGTH), (2, LENGTH), (3, MERGE_END)):
            self.text(
                44,
                y + (n - 1) * PITCH,
                "Ramp 3" if n == 3 else f"L_E{n} →",
                14,
                PAPER,
                True,
            )
            points = (
                [xy(x, n) for x in range(0, end + 1, 2)]
                if n == 2
                else [xy(0, n), xy(end, n)]
            )
            self.line(points, ROAD, 29)
        # Two distinct allowed starts. On the ramp, show the common
        # truck/car window. The car-specific cutoff depends on body length.
        for lane, start, end in (
            (1, MERGE_END, s.layout["last_start"]),
            (2, 55, MERGE_END - 72 - 24 - 7),
        ):
            x0, yy = xy(start, lane)
            self.box(x0, yy + 11, xy(end, lane)[0] - x0, 12, ZONE)
        gate = xy(boundary, 1)[0]
        self.box(gate - 1, y - 19, 3, 108 if boundary < MERGE_END else 74, CORAL)
        self.text(gate, top + 23, f"Split   {int(boundary)}", 15, CORAL, True, "center")
        self.box(xy(MERGE_END, 3)[0] - 1, y + 54, 3, 29, PAPER)
        self.text(xy(MERGE_END, 3)[0] + 10, y + 69, "Merge into 2", 13, PAPER, True)
        self.text(850, y + 35, "Through →", 14, PAPER, True, "e")
        self.text(746, top + 183, "Exit →", 14, PAPER, True, "e")
        count = s.traffic[policy][step]["state"]["sample"]["counts"]
        self.text(
            44,
            top + 182,
            f"Waiting to enter   {count['offmap']}     ·     Finished   {count['completed']} / 30",
            15,
            PAPER,
        )
        vehicles = s.traffic[policy][step]["state"]["sample"]["vehicles"]
        for car in vehicles:
            if car["target"] is None:
                continue
            for lane in car["lanes"]:
                x1, yy = xy(car["x"] - car["length"], lane)
                x2, _ = xy(car["x"], lane)
                self.view.create_rectangle(
                    self.px(x1 - 2),
                    self.px(yy - 13),
                    self.px(x2 + 2),
                    self.px(yy + 13),
                    width=max(1, self.px(2)),
                    outline=CYAN,
                )
        for car in sorted(vehicles, key=lambda c: c["slot"] == s.slot):
            owner = owners[car["slot"]]["owner"]
            front = point(car["x"], car["y"], y)
            rear = point(car["x"] - car["length"], car["y"], y)
            tint = GOLD if car["slot"] == s.slot else (BLUE, VIOLET)[owner]
            self.line([rear, front], tint, 18)
            self.text(
                (front[0] + rear[0]) / 2,
                (front[1] + rear[1]) / 2,
                worker(owner),
                12,
                NAVY,
                True,
                "center",
            )

    def focus(self, data):
        s = self.study
        self.box(902, 195, 394, 276, WASH)
        self.text(922, 222, f"Car {s.slot}   /   step {self.p.step}", 19, INK, True)
        self.text(922, 251, s.focus_id, 13, SLATE)
        for x, caption in ((1140, "Fixed"), (1242, "Moving")):
            self.text(x, 286, caption, 15, TEAL, True, "center")
        for i, (caption, key) in enumerate(
            (
                ("Moved by", "executor"),
                ("Owner at commit", "owner"),
                ("Lanes held", "held"),
            )
        ):
            yy = 318 + 34 * i
            self.text(922, yy, caption, 16, INK)
            for x, prefix in ((1140, "fixed_"), (1242, "")):
                v = data[prefix + key]
                self.text(
                    x,
                    yy,
                    lane_text(v) if key == "held" else worker(v),
                    16,
                    TEAL,
                    True,
                    "center",
                )
        self.box(922, 411, 354, 1, "#b9d1ce")
        self.text(922, 439, "Changed owner this step", 15, INK)
        self.text(1275, 439, str(data["moved"]), 19, TEAL, True, "e")

    def evidence(self, data):
        s = self.study
        self.box(902, 482, 394, 370, NAVY)
        self.text(922, 511, "One worker vs both splits", 19, PAPER, True)
        self.text(
            922,
            544,
            f"{data['matched']} / {data['total']} turns match Python",
            17,
            CYAN,
            True,
        )
        self.text(
            922,
            574,
            f"{s.audits['shifted']['claims']} vehicle-steps with two lanes held",
            15,
            PAPER,
        )
        for x, title in ((922, "Rust run"), (1138, "Total"), (1274, "Worst tick")):
            self.text(x, 621, title, 15, PALE, True, "w" if x == 922 else "e")
        for i, (policy, label) in enumerate(
            (
                ("one", "One worker"),
                ("fixed", "Two · fixed"),
                ("shifted", "Two · moving"),
            )
        ):
            timing = s.logs[policy]["metrics"]
            y = 652 + 29 * i
            self.text(922, y, label, 15, PAPER)
            self.text(
                1138, y, f"{timing['elapsed_us'] / 1000:.2f} ms", 15, PAPER, True, "e"
            )
            self.text(
                1274, y, f"{timing['worst_us'] / 1000:.3f} ms", 15, PAPER, True, "e"
            )
        self.text(922, 743, "Ordered batches  ·  12 steps per full tick", 14, PALE)
        self.box(922, 767, 354, 1, SLATE)
        self.text(922, 794, "Saved window replay", 16, PAPER, True)
        label = (
            "Use Check replay above."
            if self.proof is None
            else (
                f"Verified   {self.proof['matched']} / {self.proof['total']} steps"
                if self.proof["passed"]
                else "Replay verification failed"
            )
        )
        self.text(922, 826, label, 16, PAPER)

    def timeline(self, data):
        fault = self.study.fault
        if fault:
            self.box(24, 636, 862, 167, "#ffeadc")
            self.text(
                44, 665, "Lost reservation caught in the test copy", 20, "#872f1d", True
            )
            self.text(
                44,
                704,
                f"Step {fault['step']}    ·    Car {fault['slot']}    ·    Worker B",
                17,
                INK,
                True,
            )
            expected = " + ".join(map(str, fault["expected"]))
            self.text(
                44,
                744,
                f"Actual lanes    {expected}        /        Damaged receipt    {fault['observed'][0]}",
                17,
                INK,
                True,
            )
            self.text(
                44,
                778,
                "The car is still changing lanes. Both original recordings are intact.",
                16,
                SLATE,
            )
        else:
            self.text(24, 657, message(data), 16, INK, True)
            for i, phase in enumerate(("before", "transfer", "receive")):
                step = self.study.holds[phase]
                x = 24 + 289 * i
                active = self.p.step == step
                self.box(x, 685, 280, 118, NAVY if active else WASH)
                color = PAPER if active else INK
                self.text(
                    x + 14,
                    709,
                    f"{phase.title()}   ·   {step}",
                    16,
                    CYAN if active else TEAL,
                    True,
                )
                if self.p.step < step:
                    self.text(x + 14, 756, "Awaiting step", 15, color)
                else:
                    d = self.study.payload(step)
                    self.text(
                        x + 14,
                        745,
                        f"Moved by {worker(d['executor'])}   →   Owned by {worker(d['owner'])}",
                        15,
                        color,
                        True,
                    )
                    self.text(
                        x + 14, 780, "Held lanes   " + lane_text(d["held"]), 15, color
                    )
        self.text(
            24,
            835,
            "Shaded strips mark lane-change starts   ·   ← / →   Step once   ·   Space   Play or pause",
            15,
            SLATE,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    study = Study(seed=args.seed)
    root = tk.Tk()
    NativeHandoffWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
