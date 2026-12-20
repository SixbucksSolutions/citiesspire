"""Follow opposing traffic on a schematic five-lane bridge in each direction."""

import argparse
import tkinter as tk

from comparison_window import GOLD, WASH, ComparisonWindow
from replay_demo import CYAN, INK, MINT, NAVY, PAPER
from report_canvas import SLATE
from twoway_playback import Playback
from twoway_study import Study

STOPS = tuple(
    (name.lower(), name)
    for name in (
        "Start",
        "Deck",
        "Claim",
        "Crossing",
        "Receiving",
        "Queue",
        "Release",
        "Final",
    )
)
ROAD = "#294756"
BLUE = "#a9dfff"
CORAL = "#ffab98"


def station(value):
    """Project the shared SF-to-Oakland station onto the overview."""
    return 92 + value * 0.51


def held_lanes(mask):
    """Decode the engine's lane reservation mask, without inferring occupancy."""
    return [lane for lane in range(1, 6) if mask & (1 << lane)]


def proof_detail(proof):
    """Unparseable turns still have a one-based file position."""
    if proof is None:
        return "Use Check replay to test the file."
    if first := proof.get("first"):
        step = first.get("step", first.get("tick"))
        if type(step) is int and 0 <= step <= 1_000_000_000:
            return f"First difference at step {step}"
        if "record" in first:
            return f"First difference at record {first['record']}"
    if proof.get("passed"):
        return "All recorded turns matched."
    return "Recording unavailable"


def message(payload):
    """Explain the selected state using the engine's current phase."""
    phase = payload["phase"]
    return {
        "start": (
            "Follow truck #101 from Oakland to San Francisco.",
            "Press Play to watch both directions. Switch trucks to compare them at the same step.",
        ),
        "deck": (
            "West truck #101 reaches the five-lane deck.",
            "L_W1–5 run west above the eastbound lanes L_E1–5.",
        ),
        "claim": (
            "Both trucks start moving from lane 4 to lane 3.",
            "Each truck holds two lanes until its rear clears lane 4. The outlines show the held lanes.",
        ),
        "crossing": (
            "The trucks pass each other mid-change.",
            "Choose the other truck above. Each holds lanes 3 and 4 on its own deck.",
        ),
        "receiving": (
            "West truck #101 reaches the SF receiving road.",
            "The truck still needs space beyond the bridge. Watch the closed gate on the left.",
        ),
        "queue": (
            "Westbound traffic waits for receiving space.",
            "Queued vehicles remain unfinished. Eastbound traffic continues on its separate road.",
        ),
        "release": (
            "The westbound downstream gate opens.",
            "Drivers still need space and travel time to leave the receiving road.",
        ),
        "final": (
            f"{payload['completed']} of {payload['requested']} trips finished.",
            "Choose Check replay to verify each vehicle’s direction and movement against the recording.",
        ),
        "motion": (
            "Follow the selected truck through the corridor.",
            "Switch trucks at any time. Selection pauses this step and preserves the same run.",
        ),
    }[phase]


class TwoWayWindow(ComparisonWindow):
    def __init__(self, root, *, study=None, directory=None):
        study = study if study is not None else Study(seed=42)
        self.attachments = study.setup()["layout"]["attachments"]
        super().__init__(
            root,
            "Two-way",
            study,
            Playback,
            directory,
        )

    def follow(self, direction):
        self.cancel()
        self.p.follow(direction)
        self.draw()

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        for i, (direction, label) in enumerate(
            (("west", "West truck"), ("east", "East truck"))
        ):
            self.button(
                20 + i * 135,
                80,
                125,
                label,
                lambda d=direction: self.follow(d),
                active=self.p.direction == direction,
            )
        for i, (key, label) in enumerate(STOPS):
            at = 0 if key == "start" else self.study.holds.get(key)
            if at is not None:
                self.button(
                    300 + i * 125,
                    80,
                    115,
                    label,
                    lambda t=at: self.seek(t),
                    active=self.p.step == at,
                )
        sample = self.study.sample(self.p.step)
        payload = self.study.payload(self.p.step, self.p.direction)
        self.overview(sample, payload)
        self.detail(sample, payload)
        self.summary(payload)
        title, detail = message(payload)
        self.box(24, 714, 898, 142, WASH)
        self.text(44, 742, title, 22, INK, True)
        self.text(44, 776, detail, 15, SLATE)
        self.text(
            44,
            806,
            "Synthetic traffic · schematic distance · shore attachments estimated",
            15,
            SLATE,
        )
        self.text(
            44,
            836,
            "Space plays / pauses    ← / → steps    Stops follow the west truck and queue",
            15,
            SLATE,
        )

    def overview(self, sample, payload):
        self.text(24, 155, "FULL CORRIDOR", 15, SLATE, True)
        self.text(
            238,
            155,
            f"Gold · {self.p.direction} truck #{payload['slot']}",
            16,
            INK,
            True,
        )
        self.text(24, 186, "San Francisco", 17, INK, True)
        self.text(898, 186, "Oakland", 17, INK, True, "e")
        self.box(24, 207, 898, 290, NAVY)
        self.text(
            44,
            226,
            "Estimated shore attachments · through traffic only",
            14,
            PAPER,
        )
        for direction, top in (("west", 268), ("east", 394)):
            label = "EAST → Oakland" if direction == "east" else "WEST ← San Francisco"
            self.text(44, top - 20, label, 14, MINT, True)
            for lane in range(1, 6):
                yy = top + (lane - 1) * 18
                self.box(station(0), yy - 7, station(1500) - station(0), 14, ROAD)
                self.text(
                    64, yy, f"L_{direction[0].upper()}{lane}", 12, PAPER, True, "center"
                )
            for edge in (380, 1280):
                self.box(station(edge), top - 10, 2, 92, CYAN)
            if direction == "west":
                self.box(
                    station(240),
                    top - 10,
                    3,
                    92,
                    MINT if sample["west_open"] else CORAL,
                )
            for attachment in self.attachments:
                if attachment["direction"] == direction:
                    xx = station(attachment["station"])
                    yy = top + (attachment["lane"] - 1) * 18
                    self.box(xx - 4, yy - 6, 8, 12, CORAL)
            for row in sample["vehicles"]:
                if row["direction"] != direction:
                    continue
                xx = station(row["station"])
                yy = top + row["y"] / 24 * 18
                length = row["length"] * 0.51
                left = xx - length if direction == "east" else xx
                focus = direction == self.p.direction and row["slot"] == payload["slot"]
                if focus:
                    self.box(left - 2, yy - 6, length + 4, 12, PAPER)
                self.box(left, yy - 4, length, 8, GOLD if focus else BLUE)
        self.text(
            44,
            484,
            "Pink marks ramp connections. Cyan marks deck edges. The selected truck is gold.",
            14,
            PAPER,
        )

    def detail(self, sample, payload):
        self.text(24, 521, "TRACKED DETAIL", 15, SLATE, True)
        self.text(
            238,
            521,
            f"{payload['direction'].capitalize()} truck #{payload['slot']} · {payload['segment']}",
            17,
            INK,
            True,
        )
        self.box(24, 542, 898, 154, NAVY)
        selected = next(
            (
                r
                for r in sample["vehicles"]
                if r["direction"] == self.p.direction and r["slot"] == payload["slot"]
            ),
            None,
        )
        self.text(44, 563, "Approach → deck → receiving road → completed", 15, PAPER)
        lanes = held_lanes(payload["held"])
        for lane in range(1, 6):
            yy = 588 + (lane - 1) * 19
            self.text(
                64,
                yy,
                f"L_{self.p.direction[0].upper()}{lane}",
                12,
                PAPER,
                True,
                "center",
            )
            self.box(92, yy - 7, 475, 14, CYAN if lane in lanes else ROAD)
            self.box(94, yy - 5, 471, 10, ROAD)
        if selected is not None:
            center = selected["station"]
            for row in sample["vehicles"]:
                if row["direction"] != self.p.direction:
                    continue
                relative = (row["station"] - center) * 2
                if -200 <= relative <= 200:
                    xx = 330 + relative
                    yy = 588 + row["y"] / 24 * 19
                    length = row["length"] * 2
                    left = xx - length if self.p.direction == "east" else xx
                    self.box(
                        left,
                        yy - 5,
                        length,
                        10,
                        GOLD if row["slot"] == payload["slot"] else BLUE,
                    )
        self.text(
            598,
            592,
            "Held lanes · "
            + (
                ", ".join(f"L_{self.p.direction[0].upper()}{n}" for n in lanes)
                or "none"
            ),
            16,
            PAPER,
            True,
        )
        self.text(
            598,
            620,
            f"SF receiving gate · {'open' if sample['west_open'] else 'closed'}",
            15,
            PAPER,
        )
        self.text(
            598,
            648,
            f"Queued E {payload['east_queued']} / W {payload['west_queued']}",
            15,
            PAPER,
        )
        self.text(598, 676, "Outline = lane reservation", 14, PAPER)

    def summary(self, payload):
        self.box(944, 144, 352, 400, WASH)
        self.text(964, 177, "BOTH DIRECTIONS", 19, INK, True)
        for i, (label, key) in enumerate(
            (
                ("East completed", "east_completed"),
                ("West completed", "west_completed"),
                ("East queued now", "east_queued"),
                ("West queued now", "west_queued"),
                ("Requested total", "requested"),
                ("Completed total", "completed"),
                ("Unfinished total", "unfinished"),
            )
        ):
            y = 220 + i * 43
            self.text(964, y, label, 16, INK, True)
            self.text(1276, y, str(payload[key]), 22, INK, True, "e")
        self.text(964, 528, "Queued is part of unfinished.", 15, SLATE)
        self.box(944, 563, 352, 293, NAVY)
        proof = self.proof if self.proof is not None else self.study.result
        self.text(964, 599, "Replay evidence", 21, PAPER, True)
        self.text(
            964,
            642,
            "Verified" if proof["passed"] else "Verification failed",
            20,
            MINT if proof["passed"] else CORAL,
            True,
        )
        self.text(
            964,
            683,
            f"{proof['matched']} / {proof['total']} matching records",
            16,
            PAPER,
        )
        self.text(
            964,
            724,
            "Window recording" if self.proof is not None else "Study comparison",
            16,
            PAPER,
        )
        detail = proof_detail(self.proof if proof["passed"] else proof)
        self.text(964, 770, detail, 15, PAPER)
        self.text(964, 811, "This comparison covers one run.", 15, PAPER)
        self.text(964, 836, "Real-world validation is pending.", 15, PAPER)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    study = Study(seed=args.seed)
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    TwoWayWindow(root, study=study)
    root.mainloop()


if __name__ == "__main__":
    main()
