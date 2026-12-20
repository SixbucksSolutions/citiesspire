"""Step through Rust passing and exit decisions with an exact Python reference."""

import argparse
import tkinter as tk

from choice_flow import MERGE_END
from comparison_window import WASH, ComparisonWindow
from loop_flow import LENGTH
from native_weave_playback import Playback
from native_weave_study import Study
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL
from weave_demo import ORIGIN, SCALE, project

CAR = "#ffcf69"
TRUCK = "#9ddfff"
RED = "#832f1a"
ROAD = "#243e4c"
LEFT, RIGHT = 95, 787
PASS_ZOOM = 2.0


def body(frame):
    return next((v for v in frame.get("vehicles", []) if v["slot"] == 0), None)


def number(value):
    return "—" if value is None else f"{value:.2f}"


class NativeWeaveWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        super().__init__(
            root, "Rust weave", Study() if study is None else study, Playback, directory
        )

    def check(self):
        self.checked_step = self.p.step
        super().check()

    def select(self, case):
        if case != self.study.case:
            self.cancel()
            self.proof = None
            self.p.select(case)
            self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        case = self.study.case
        for i, name in enumerate(("pass", "weave")):
            self.button(
                24 + i * 112,
                80,
                100,
                name.title(),
                lambda n=name: self.select(n),
                active=case == name,
            )
        stops = [("start", 0), *self.study.holds.items()]
        for i, (name, step) in enumerate(stops):
            self.button(
                265 + i * 132,
                80,
                122,
                name.title(),
                lambda s=step: self.seek(s),
                active=self.p.step == step,
            )
        sample = self.p.current
        arms = ("baseline", "candidate") if case == "pass" else ("open", "closed")
        names = (
            ("Keep lane", "Allow pass") if case == "pass" else ("Open gap", "Tight gap")
        )
        # A drained side emits no more frames. Keep the final counters only.
        frames = [
            sample[k] or {"vehicles": [], "counts": self.study.last_counts[k]}
            for k in arms
        ]
        layout = self.study.setup()["layout"]
        # Keep the complete weave visible even before car 0 enters. Only
        # the passing comparison follows the driver with a closer camera.
        origin = 0
        if case == "pass":
            focus = next((body(f) for f in frames if body(f)), None)
            position = (
                focus["x"]
                if focus
                else (LENGTH if any(f["counts"]["completed"] for f in frames) else 0)
            )
            origin = max(0, min(position - 195, LENGTH - 290))
        self.box(24, 149, 763, 48, NAVY)
        for x, color, label in (
            (42, CAR, "Car 0"),
            (182, TRUCK, "Truck 1"),
            (340, CYAN, "Reserved lanes"),
        ):
            self.box(x, 166, 20, 13, color)
            self.text(x + 30, 173, label, 15, PAPER, True)
        for i, (frame, name) in enumerate(zip(frames, names, strict=True)):
            self.road(frame, 218 + i * 208, origin, name, layout)
        self.text(
            24,
            653,
            "Both roads run east →    ·    Same scale and simulation step",
            16,
            INK,
            True,
        )
        self.text(
            24,
            686,
            "Cyan brackets mark both lanes until the vehicle clears its original lane.",
            15,
            SLATE,
        )
        self.text(24, 724, "Car 0 has the same ID in both runs", 15, SLATE)
        identity = self.study.focus_id
        self.text(24, 754, identity, 14, INK, True)
        self.text(
            24,
            803,
            "← / →  Step once     Space  Play / pause     Stops above pause at key events",
            15,
            SLATE,
        )
        self.text(
            24,
            846,
            "Synthetic traffic · Map units and movement steps · Not calibrated for real traffic",
            14,
            SLATE,
        )
        self.details(frames, names)

    def road(self, frame, top, origin, name, layout):
        weave = self.study.case == "weave"
        length = layout.get("length", LENGTH)
        zoom = (RIGHT - LEFT) / length if weave else PASS_ZOOM
        end_view = length if weave else min(length, origin + (RIGHT - LEFT) / zoom)
        lateral_scale = 1.22 if weave else 1.45
        self.text(24, top, name + "  /  Rust", 18, INK, True)
        self.text(
            RIGHT,
            top,
            f"{origin:.0f} – {end_view:.0f} map units →",
            14,
            SLATE,
            False,
            "e",
        )
        y = top + 34
        self.box(24, y - 21, 763, 151, SOFT)

        def point(x, lateral):
            if weave:
                px, py = project(x, lateral)
                x, lateral = (px - ORIGIN) / SCALE, py / SCALE
            return LEFT + (x - origin) * zoom, y + lateral * lateral_scale

        def line(points, color, width):
            self.view.create_line(
                *(self.px(c) for p in points for c in p),
                fill=color,
                width=self.px(width),
            )

        merge = layout.get("merge_end", MERGE_END)
        for lane in (1, 2, 3):
            end = merge if lane == 3 else length
            points = [
                point(x, (lane - 1) * 24)
                for x in range(max(0, int(origin)), int(min(end, end_view)) + 1, 2)
            ]
            if len(points) > 1:
                line(points, ROAD, 27 if weave else 32)
            if points:
                self.text(
                    58,
                    y + (lane - 1) * 24 * lateral_scale,
                    f"L_E{lane}" if lane != 3 else "Ramp 3",
                    13,
                    INK,
                    True,
                    "center",
                )
        merge_x, merge_y = point(merge, 48)
        if LEFT + 10 < merge_x < RIGHT - 10:
            line([(merge_x, merge_y - 14), (merge_x, merge_y + 14)], PAPER, 3)
        if merge_x > LEFT:
            self.text(
                merge_x - 6 if weave else RIGHT - 12,
                y + 112,
                "Ramp 3 merges into 2",
                13,
                INK,
                True,
                "e",
            )
        markers = (
            ((layout.get("last_start"), "Last start"), (layout.get("fork"), "Fork"))
            if weave
            else ((layout.get("stop_x"), "Gate"),)
        )
        for distance, label in markers:
            if distance is not None:
                xx, _ = point(distance, 0)
                if LEFT + 35 < xx < RIGHT - 35:
                    line([(xx, y - 18), (xx, y + 50)], MINT, 2)
                    self.text(xx, y + 112, label, 13, INK, True, "center")
        for v in frame["vehicles"]:
            front, cy = point(v["x"], v["y"])
            rear, ry = point(v["x"] - v["length"], v["y"])
            if front <= LEFT or rear >= RIGHT:
                continue
            front, rear = min(front, RIGHT), max(rear, LEFT)
            if v["target"] is not None:
                for lane in v["lanes"]:
                    a, yy = point(v["x"] - v["length"], (lane - 1) * 24)
                    b, by = point(v["x"], (lane - 1) * 24)
                    a, b = max(LEFT, a - 2), min(RIGHT, b + 2)
                    line([(a, yy - 12), (b, by - 12)], CYAN, 3)
                    line([(a, yy + 12), (b, by + 12)], CYAN, 3)
            color = {0: CAR, 1: TRUCK}.get(v["slot"], PAPER)
            line([(rear, ry), (front, cy)], color, 16)
            if front - rear >= 14:
                self.text(
                    (rear + front) / 2,
                    (ry + cy) / 2,
                    str(v["slot"]),
                    12,
                    NAVY,
                    True,
                    "center",
                )
        car = body(frame)
        status = (
            "Not on road"
            if car is None
            else f"Car 0 · source {car['lane']} → target {car['target'] if car['target'] is not None else '—'}    Held lanes "
            + " + ".join(map(str, car["lanes"]))
        )
        self.text(24, top + 170, status, 15, INK, True)

    def details(self, frames, names):
        self.box(813, 132, 507, 742, WASH)
        self.text(837, 170, "Decision evidence", 22, INK, True)
        self.text(
            837,
            204,
            f"Step {self.p.step}  ·  {self.study.payload(self.p.step)['phase'].title()}",
            16,
            TEAL,
            True,
        )
        for i, (frame, name) in enumerate(zip(frames, names, strict=True)):
            y = 248 + i * 156
            self.text(837, y, name, 18, INK, True)
            counts = frame["counts"]
            self.text(
                837,
                y + 33,
                f"Finished {counts.get('completed', 0)}    Queued {counts.get('queued', 0)}",
                16,
                INK,
            )
            if self.study.case == "weave":
                driver = frame.get("driver", {})
                self.text(
                    837,
                    y + 63,
                    "Car 0 · "
                    + driver.get("outcome", "approaching").replace("_", " ")
                    + f" · {self.study.trips[('open', 'closed')[i]]['travel']} steps total",
                    16,
                    INK,
                    True,
                )
                test = driver.get("last_test")
                text = (
                    "Gap not tested yet"
                    if not test
                    else f"Front {number(test['front_gap'])} / needed {number(test['front_required'])}"
                )
                self.text(837, y + 93, text, 15, SLATE)
                if test:
                    self.text(
                        837,
                        y + 120,
                        f"Test step {test['step']} · {test['decision'].replace('_', ' ')}",
                        14,
                        SLATE,
                    )
            else:
                trip = self.study.trips[("baseline", "candidate")[i]]
                self.text(
                    837, y + 65, f"Car 0 travel · {trip['travel']} steps", 17, INK, True
                )
                self.text(837, y + 96, "Full-run result, including waiting", 14, SLATE)
        if self.study.case == "pass":
            saved = self.study.final["effects"]["focus_saved"]
            self.text(837, 566, f"Car 0 saves {saved} movement steps", 19, TEAL, True)
        else:
            self.text(
                837, 566, "Ramp truck arrives one step later below", 17, TEAL, True
            )
        self.box(813, 604, 507, 270, NAVY)
        result = self.study.result
        self.text(837, 644, "Exact Rust vs Python", 21, PAPER, True)
        self.text(
            837,
            684,
            f"{'MATCH' if result['passed'] else 'MISMATCH'} · {result['matched']} / {result['total']} records",
            19,
            MINT if result["passed"] else CAR,
            True,
        )
        proof = self.proof
        replay_title = "Saved-window replay"
        if proof is not None:
            replay_title += f" · checked at {self.checked_step}"
        self.text(837, 736, replay_title, 18, PAPER, True)
        message = "Press Check replay to verify recorded steps"
        if proof is not None:
            message = f"{'PASS' if proof['passed'] else 'FAIL'} · {proof['matched']} / {proof['total']} records"
        self.text(837, 772, message, 16, MINT if proof and proof["passed"] else PAPER)
        self.text(837, 828, "Agreement covers this case and these inputs.", 14, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    study = Study(args.seed)
    root = tk.Tk()
    NativeWeaveWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
