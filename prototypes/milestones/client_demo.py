"""Watch one five-case recording and inspect its replay evidence."""

import argparse
import subprocess
import tkinter as tk
from pathlib import Path

from client_playback import Playback
from client_study import Study
from comparison_window import GOLD, WASH, ComparisonWindow
from fixture_format import LIMIT
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, TEAL
from route_view import ROAD, ribbon, route_y

STOPS = (
    ("start", "Run start"),
    ("merge", "Merge"),
    ("pass", "Pass"),
    ("detour", "Detour"),
    ("isolated", "No route"),
    ("bridge", "Two-way"),
    ("final", "Final"),
)
STAGES = (
    ("simulation", "Simulation"),
    ("samples", "Frame extraction"),
    ("projection", "Turn projection"),
    ("encoding", "JSON encoding"),
)
TITLES = {
    "merge": "Merge · queue and receiving space",
    "pass": "Pass · car 0 overtakes the truck",
    "detour": "Detour · closed road",
    "isolated": "No route · unserved demand",
    "bridge": "Two-way · opposing bridge traffic",
}


def proof_detail(proof):
    """Keep the first divergence precise, including malformed-record positions."""
    if proof is None:
        return "Check replay verifies the window recording."
    if first := proof.get("first"):
        if "tick" in first:
            return f"Tick {first['tick']} · {first.get('case', 'recording')} · local step {first.get('step', '?')}"
        return f"First difference at record {first.get('record', '?')}"
    return (
        "All committed turn bytes match."
        if proof.get("passed")
        else "Recording unavailable or verification failed."
    )


class ClientWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        self.fault: dict | None = None
        super().__init__(
            root,
            "Replay lab",
            study if study is not None else Study(seed=42),
            Playback,
            directory,
        )

    def camera(self, name):
        self.cancel()
        self.p.move_camera(name)
        self.draw()

    def inject(self):
        self.cancel()
        self.p.running = False
        try:
            self.fault = self.study.inject()
            self.p.verified(self.fault)
        except OSError, subprocess.SubprocessError, ValueError, RuntimeError:
            self.fault = {"passed": False, "detected": False, "unavailable": True}
        self.draw()

    def check(self):
        self.fault = None
        super().check()

    def restore(self):
        self.fault = None
        self.check()

    def play(self):
        if self.p.complete:
            self.fault = None
        super().play()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (key, label) in enumerate(STOPS):
            at = 0 if key == "start" else self.study.holds[key]
            self.button(
                24 + i * 123,
                80,
                113,
                label,
                lambda t=at: self.seek(t),
                active=self.p.step == at,
            )
        self.button(
            1000,
            80,
            132,
            "Overview",
            lambda: self.camera("overview"),
            active=self.p.camera == "overview",
        )
        self.button(
            1144,
            80,
            152,
            "Follow",
            lambda: self.camera("follow"),
            active=self.p.camera == "follow",
        )
        scene = self.study.scene(self.p.step)
        self.text(24, 160, TITLES[scene["case"]], 23, INK, True)
        self.text(
            24,
            194,
            f"One recording · global step {self.p.step} · case step {scene['local_step']}",
            16,
            SLATE,
        )
        self.road(scene)
        self.costs()
        self.evidence(scene)

    def road(self, scene):
        self.box(24, 218, 852, 330, NAVY)
        following = self.p.camera == "follow"
        focus = next(
            (v for v in scene["vehicles"] if v["slot"] == scene["focus_slot"]), None
        )
        center = focus["station"] if following and focus else scene["length"] / 2
        span = min(260, scene["length"]) if following and focus else scene["length"]
        left = center - span / 2
        scale = 738 / span

        def project(station):
            return 112 + (station - left) * scale

        self.text(
            44,
            242,
            "FOLLOW CAMERA" if following and focus else "FULL ROAD OVERVIEW",
            15,
            MINT,
            True,
        )
        self.text(
            856,
            242,
            f"Vehicle {scene['focus_slot']}  ·  {scene['focus_id']}",
            14,
            PAPER,
            False,
            "e",
        )
        directions = ("west", "east") if scene["case"] == "bridge" else ("east",)
        branch = scene["case"] in ("detour", "isolated")
        for index, direction in enumerate(directions):
            top = 308 + index * 126
            self.text(
                44,
                top - 28,
                "EAST →" if direction == "east" else "WEST ←",
                14,
                PAPER,
                True,
            )
            for lane in range(1, scene["lanes"] + 1):
                yy = top + (lane - 1) * 18
                end = scene["length"]
                if scene["case"] in ("merge", "pass") and lane == 3:
                    end = 350
                if scene["case"] in ("detour", "isolated") and lane > 1:
                    end = 500
                road_end = min(850, project(end))
                if scene["case"] == "merge" and lane == 1:
                    continue
                road_start = max(110, project(0))
                if road_end > road_start:
                    if branch:
                        start = max(0, left)
                        finish = min(end, left + span)
                        ribbon(
                            self,
                            project,
                            start,
                            finish,
                            (lane - 1) * 24,
                            top,
                            18,
                            7,
                            ROAD,
                        )
                    else:
                        self.box(road_start, yy - 7, road_end - road_start, 14, ROAD)
                        if (
                            lane == 3
                            and scene["case"] in ("merge", "pass")
                            and 110 <= project(end) <= 850
                        ):
                            self.box(project(end), yy - 9, 3, 18, PAPER)
                            self.text(
                                project(end),
                                yy + 22,
                                "Lane ends",
                                12,
                                PAPER,
                                True,
                                "center",
                            )
                label = f"L_{'E' if direction == 'east' else 'W'}{lane}"
                self.text(48, yy, label, 12, PAPER, True)
            for row in scene["vehicles"]:
                if row["direction"] != direction:
                    continue
                x = project(row["station"])
                width = max(7, row["length"] * scale)
                x = x - width if direction == "east" else x
                if x + width < 110 or x > 850:
                    continue
                x1, x2 = max(110, x), min(850, x + width)
                yy = (
                    route_y(row["station"] - row["length"] / 2, row["y"], top, 18)
                    if branch
                    else top + row["y"] / 24 * 18
                )
                selected = row["slot"] == scene["focus_slot"]
                if branch:
                    ribbon(
                        self,
                        project,
                        max(left, row["station"] - row["length"]),
                        min(left + span, row["station"]),
                        row["y"],
                        top,
                        18,
                        5,
                        GOLD if selected else MINT,
                    )
                else:
                    self.box(x1, yy - 5, x2 - x1, 10, GOLD if selected else MINT)
            gate = scene.get("gate")
            if (
                gate is not None
                and (scene["case"] != "bridge" or direction == "west")
                and 110 <= project(gate) <= 850
            ):
                self.box(project(gate), top - 10, 3, scene["lanes"] * 18, GOLD)
        if branch:
            for station, label, lateral in (
                (290, "Freeway", 0),
                (290, "Surface", 24),
                (500, "Rejoin", 0),
            ):
                xx = project(station)
                if 140 <= xx <= 820:
                    self.text(
                        xx,
                        route_y(station, lateral, 308, 18) - 18,
                        label,
                        12,
                        PAPER,
                        True,
                        "center",
                    )
            marker = project(230)
            if 110 <= marker <= 850:
                for lane in range(scene["closed"]):
                    yy = route_y(230, lane * 24, 308, 18)
                    self.box(marker, yy - 8, 4, 16, "#ffab98")
            self.text(
                44,
                446,
                f"Turns closed at station 230 · {scene['closed']}",
                14,
                PAPER,
            )
        if scene["case"] != "bridge":
            note = {
                "merge": "A car merging into a queue holds both lanes until its rear clears.",
                "pass": "The recording includes both runs. This view shows the one that allows a pass.",
                "detour": "Driver 60 can switch to the surface lane when the freeway turn closes.",
                "isolated": "Driver 60 loses both turns. Truck 38 can still reach the exit.",
            }[scene["case"]]
            self.text(44, 401, note, 17, PAPER, True)
        self.text(
            44,
            529,
            "Gold vehicle · tracked trip     /     Yellow bar · closed gate     /     Schematic units",
            14,
            PAPER,
        )

    def costs(self):
        self.box(900, 148, 396, 400, WASH)
        self.text(920, 173, "FULL RUN BY STAGE", 18, INK, True)
        self.text(
            920, 203, f"Median µs · {self.study.repeats} matched pairs", 15, SLATE
        )
        self.text(920, 243, "Leader lookup", 15, INK, True)
        self.text(1125, 243, "Python", 15, INK, True, "center")
        self.text(1250, 243, "Rust", 15, INK, True, "center")
        maxima = {
            backend: max(STAGES, key=lambda s, b=backend: self.study.costs[b][s[0]])[0]
            for backend in ("python", "rust")
        }
        for i, (key, label) in enumerate((*STAGES, ("total", "Total"))):
            yy = 282 + i * 43
            self.text(920, yy, label, 14, INK, key == "total")
            for backend, x in (("python", 1125), ("rust", 1250)):
                hot = maxima[backend] == key
                if hot:
                    self.box(x - 43, yy - 15, 86, 30, TEAL)
                self.text(
                    x,
                    yy,
                    f"{self.study.costs[backend][key]:,}",
                    15,
                    PAPER if hot else INK,
                    True,
                    "center",
                )
        self.text(920, 493, "Green marks the slowest stage.", 14, SLATE)
        self.text(920, 519, "Only the leader lookup switches to Rust.", 14, SLATE)

    def evidence(self, scene):
        self.box(24, 570, 1272, 286, WASH)
        self.text(44, 599, "REPLAY EVIDENCE", 18, INK, True)
        self.text(
            300,
            599,
            "Window recording"
            if self.proof is not None
            else "Original study comparison",
            15,
            SLATE,
        )
        proof = self.proof if self.proof is not None else self.study.result
        self.text(
            44,
            635,
            f"{'PASS' if proof.get('passed') else 'FAIL'} · {proof.get('matched', 0)} / {proof.get('total', 0)} turns · {self.study.result['ids']} stable vehicle IDs",
            20,
            INK,
            True,
        )
        self.text(44, 669, proof_detail(proof), 16, SLATE)
        if first := proof.get("first"):
            self.text(548, 669, str(first.get("field", ""))[:74], 14, INK)
        self.text(
            44,
            700,
            f"Finished {scene['completed']} · queued {scene['queued']} · unserved {scene['unserved']} · synthetic cases · real-world validation pending",
            15,
            SLATE,
        )
        self.button(1000, 586, 132, "Inject fault", self.inject)
        self.button(1144, 586, 132, "Restore", self.restore)
        fault = self.fault
        self.text(
            44,
            741,
            "Private fault copy · "
            + (
                "not injected"
                if fault is None
                else "DETECTED"
                if fault.get("detected")
                else "verification failed"
            ),
            17,
            INK,
            True,
        )
        if fault:
            self.text(44, 773, proof_detail(fault), 15, SLATE)
            field = (fault.get("first") or {}).get("field", "No field available")
            self.text(44, 803, field, 13, SLATE)
        else:
            self.text(
                44,
                782,
                "Inject fault changes one lane in a copy. Compare the reported tick and field, then choose Restore.",
                16,
                SLATE,
            )
        self.text(
            44,
            836,
            "Space plays / pauses · ← / → steps · cameras pause at the same step · Restore checks the real recording",
            14,
            SLATE,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--seed", type=int)
    source.add_argument("--commands", type=Path)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    if args.commands is not None:
        with args.commands.open("rb") as commands:
            study = Study(stream=commands.read(LIMIT + 1))
    else:
        study = Study(seed=42 if args.seed is None else args.seed)
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    ClientWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
