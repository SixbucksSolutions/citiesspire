"""Inspect the evidence for a bounded, schematic I-80 corridor."""

import argparse
import tkinter as tk

from demo_window import fit_demo
from playtest_watch import start_for_window
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL, ReportCanvas
from shore_inventory import Lane, inspect_direction, inventory
from shore_playback import Playback

W, H = 1320, 874
PANEL = 874
MIST = "#eef3ee"
WATER = "#cbe5e8"
LAND = "#e6eadb"
ROAD = "#324c59"
COPPER = "#783311"
GOLD = "#ffd28a"
PLUM = "#562d58"
PINK = "#ffe0f1"
TABS = (
    ("sf", "SF ramp"),
    ("deck", "Deck lanes"),
    ("oakland", "Oakland ramp"),
    ("crossing", "Check crossing"),
)


def label(lane: Lane) -> str:
    if lane.role == "deck":
        return "Deck " + lane.slot
    return ("SF" if lane.shore == "sf" else "Oakland") + " R" + lane.slot


class ShoreWindow(ReportCanvas):
    def __init__(self, root, *, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Shore atlas")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.buttons = []
        self.book = inventory()
        self.p = Playback(directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.show("east", "deck")

    def close(self):
        self.p.close()
        self.reader.set()
        self.root.destroy()

    def show(self, direction, selection):
        self.report = inspect_direction(direction)
        self.lanes = {
            lane.key: lane
            for lane in self.book.lanes
            if lane.direction in (direction, "surface")
        }
        self.groups = {
            "deck": [lane for lane in self.lanes.values() if lane.role == "deck"],
            "sf": [lane for lane in self.lanes.values() if lane.shore == "sf"],
            "oakland": [
                lane for lane in self.lanes.values() if lane.shore == "oakland"
            ],
            "crossing": [
                lane for lane in self.lanes.values() if lane.role == "surface"
            ],
        }
        self.joins = [
            m
            for m in self.book.movements
            if m.direction == direction and m.status == "estimated"
        ]
        self.selected = self.groups[selection]
        affected = {lane.key for lane in self.selected}
        self.visible = [
            m for m in self.joins if m.from_lane in affected or m.to_lane in affected
        ]
        self.p.show(
            direction,
            selection,
            {
                "lanes": len(self.selected),
                "estimated": len(self.visible),
                "connected": bool(self.report["path"]),
                "crossing_route": bool(self.report["crossing_routes"]),
            },
        )
        self.draw()

    def stroke(self, points, color, width=2, *, dashed=False):
        self.view.create_line(
            *(self.px(n) for n in points),
            fill=color,
            width=max(1, self.px(width)),
            dash=(self.px(8), self.px(5)) if dashed else (),
            capstyle="round",
            joinstyle="round",
        )

    def arrow(self, x, y, color):
        d = 1 if self.p.direction == "east" else -1
        self.stroke([x - 12 * d, y, x + 12 * d, y], color)
        self.stroke([x + 5 * d, y - 5, x + 12 * d, y, x + 5 * d, y + 5], color)

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(210, 31, "Shore atlas", 18, MINT)
        self.text(398, 32, "I-80    /    San Francisco–Oakland Bay Bridge", 16, PAPER)
        for i, direction in enumerate(("east", "west")):
            self.button(
                958 + i * 174,
                14,
                162,
                direction.title() + "bound",
                lambda d=direction: self.show(d, self.p.selection),
                active=direction == self.p.direction,
                dark=True,
            )
        self.box(0, 64, W, 66, MIST)
        for i, (key, label) in enumerate(TABS):
            self.button(
                24 + 204 * i,
                79,
                192,
                label,
                lambda k=key: self.show(self.p.direction, k),
                active=self.p.selection == key,
            )
        self.text(
            1294,
            96,
            "Inventory v1    /    Schematic    /    No live traffic",
            15,
            SLATE,
            True,
            "e",
        )
        self.diagram()
        self.table()
        self.detail()

    def diagram(self):
        east = self.p.direction == "east"
        sel = self.p.selection
        self.text(
            24,
            165,
            "San Francisco    →    Oakland"
            if east
            else "San Francisco    ←    Oakland",
            22,
            INK,
            True,
        )
        self.text(848, 165, "Eastbound" if east else "Westbound", 17, TEAL, True, "e")
        self.box(24, 194, 826, 350, WATER)
        self.box(24, 194, 259, 350, LAND)
        self.box(655, 194, 195, 350, LAND)
        for i in range(6):
            self.box(283 + i * 5, 194, 5, 10 + i * 8, LAND)
            self.box(650 - i * 5, 544 - 10 - i * 8, 5, 10 + i * 8, LAND)
        for x, y in (
            (342, 221),
            (354, 240),
            (521, 503),
            (478, 491),
            (574, 218),
            (314, 517),
        ):
            self.box(x, y, 26, 2, "#9dc8cd")
        # The local road passes under the drawing. Never add a node at the overlap.
        self.box(221, 194, 44, 350, PLUM if sel == "crossing" else SLATE)
        for y in (232, 507):
            self.stroke([243, y - 13, 243, y + 13], PINK)
            self.stroke([236, y + 6, 243, y + 13, 250, y + 6], PINK)
        self.text(41, 222, "SAN FRANCISCO", 14, INK, True)
        self.text(41, 250, "Essex St" if east else "Fremont / Folsom", 16, INK, True)
        self.text(438, 224, "BAY BRIDGE", 15, INK, True, "center")
        self.text(831, 222, "OAKLAND", 14, INK, True, "e")
        self.text(831, 250, "MacArthur Maze", 16, INK, True, "e")
        centers = {lane.key: 294 + 38 * i for i, lane in enumerate(self.groups["deck"])}
        if sel == "crossing":
            self.box(213, 263, 60, 212, PLUM)
        self.box(201, 272, 447, 194, NAVY)
        for lane in self.groups["deck"]:
            y = centers[lane.key]
            active = sel == "deck" or any(
                lane.key in (m.from_lane, m.to_lane) for m in self.visible
            )
            self.box(203, y - 18, 443, 36, TEAL if active else ROAD)
            self.text(416, y, lane.slot, 16, PAPER, True, "center")
            for x in (283, 367, 465, 561):
                self.arrow(x, y, PAPER if active else "#ccdde1")
        # Ramp and deck indices come from the authored inventory, including all
        # unused slots. Short amber dashes indicate the inferred attachments.
        for side in ("sf", "oakland"):
            ramps = self.groups[side]
            left = side == "sf"
            x = 44 if left else 732
            for i, lane in enumerate(ramps):
                y = 370 + (i - (len(ramps) - 1) / 2) * 48
                move = next(
                    m for m in self.joins if lane.key in (m.from_lane, m.to_lane)
                )
                target = centers[
                    move.to_lane if move.from_lane == lane.key else move.from_lane
                ]
                coords = (
                    [138, y, 165, y, 200, target]
                    if left
                    else [649, target, 700, y, 732, y]
                )
                self.stroke(coords, NAVY, 24)
                self.stroke(coords, GOLD, 4, dashed=True)
                self.box(x, y - 17, 94, 34, TEAL if sel == side else ROAD)
                self.text(x + 22, y, "R" + lane.slot, 14, PAPER, True, "center")
                self.arrow(x + 62, y, PAPER)
        self.text(40, 511, "Local road below", 14, PLUM, True)
        self.text(831, 511, "I-580 east" if east else "I-580 west", 16, INK, True, "e")
        self.text(436, 518, "Diagram slots only", 14, INK, True, "center")
        self.box(25, 571, 24, 12, PLUM if sel == "crossing" else TEAL)
        self.text(59, 576, "Selected lanes", 14, INK, True)
        self.stroke([215, 577, 255, 577], COPPER, 3, dashed=True)
        self.text(265, 576, "Estimated connection", 14, COPPER, True)
        self.text(
            849,
            576,
            "D = deck    /    R = ramp    /    Not to scale",
            14,
            SLATE,
            False,
            "e",
        )

    def table(self):
        self.text(24, 628, "What do the sources establish?", 19, INK, True)
        self.box(24, 654, 826, 33, NAVY)
        for x, label in (
            (39, "Facility"),
            (417, "Lanes shown"),
            (553, "Lane count"),
            (717, "Attachment"),
        ):
            self.text(x, 670, label, 14, PAPER, True)
        for i, key in enumerate(("sf", "deck", "oakland", "crossing")):
            group = self.groups[key]
            lane = group[0]
            y = 687 + i * 39
            if key == self.p.selection:
                self.box(24, y, 826, 38, SOFT)
                self.box(24, y, 4, 38, TEAL)
            elif i % 2 == 0:
                self.box(24, y, 826, 38, MIST)
            name = {
                "deck": "I-80 through lanes",
                "crossing": "Local road under bridge (test)",
            }.get(key, lane.name)
            self.text(39, y + 18, name, 15, INK, True)
            self.text(417, y + 18, str(len(group)), 15, INK, True)
            sourced = lane.count_evidence.status == "sourced"
            self.text(
                553,
                y + 18,
                lane.count_evidence.status.title(),
                15,
                "#004b45" if sourced else COPPER,
                True,
            )
            self.text(
                717,
                y + 18,
                "Absent" if key == "crossing" else "Estimated",
                15,
                PLUM if key == "crossing" else COPPER,
                True,
            )

    def detail(self):
        x = PANEL + 24
        east = self.p.direction == "east"
        key = self.p.selection
        crossing = key == "crossing"
        self.box(PANEL, 130, W - PANEL, 446, MIST)
        self.box(PANEL, 576, W - PANEL, H - 576, NAVY)
        self.text(
            x,
            166,
            "CONNECTION TEST"
            if crossing
            else "EVIDENCE    /    " + ("EAST" if east else "WEST") + "BOUND",
            14,
            TEAL,
            True,
        )
        if crossing:
            self.text(x, 213, "Separate levels", 23, INK, True)
            self.text(x, 259, "A local road passes under all five lanes.", 16, INK)
            self.text(x, 286, "Does the overlap create a turn?", 16, INK)
            self.text(x, 350, "Synthetic test road", 17, PLUM, True)
            self.text(x, 387, "The drawing places the roads together.", 15, SLATE)
            self.text(x, 414, "They share no junction or ramp.", 15, SLATE)
            self.text(x, 469, "We test every lane in both directions", 15, INK)
            self.text(x, 495, "between the deck and the lower road.", 15, INK)
            self.text(x, 540, "No real underpass is implied here.", 15, PLUM, True)
            self.checks(x)
            return
        lane = self.selected[0]
        source = next(s for s in self.book.sources if s.key == lane.evidence.source)
        if key == "deck":
            title = "Five through lanes"
            notes = (
                "I-80    /    "
                + ("Toward Oakland" if east else "Toward San Francisco"),
                "Caltrans gives the count in each direction.",
            )
            caveat = (
                "D1–D5 label rows in this diagram.",
                "Exact ramp alignments are unknown.",
            )
        elif key == "sf":
            title = "Essex Street" if east else "Fremont / Folsom"
            notes = (
                "On-ramp to eastbound I-80" if east else "Off-ramp from westbound I-80",
                "Caltrans identifies the ramp and direction.",
            )
            caveat = (
                "One lane stands in for an unknown count.",
                "The connection to D3 is an estimate.",
            )
        else:
            title = "MacArthur Maze"
            notes = (
                "I-80 east   →   I-580 east" if east else "I-580 west   →   I-80 west",
                "Caltrans describes three connector lanes.",
            )
            caveat = (
                "D2–D4 are example attachment points.",
                "Current lane striping needs verification.",
            )
        self.text(x, 211, title, 24, INK, True)
        self.text(x, 253, notes[0], 17, TEAL, True)
        self.text(x, 287, notes[1], 15, INK)
        self.box(x, 318, 396, 93, SOFT)
        agency = (
            "Caltrans   /   District 4"
            if key != "oakland"
            else "Caltrans   /   MacArthur Maze"
        )
        self.text(x + 15, 344, agency, 16, INK, True)
        self.text(
            x + 15,
            380,
            ("Bridge work notice   ·   " + source.version)
            if key != "oakland"
            else "Vertical clearance study   ·   Feb 2020   §1.4.1",
            14,
            INK,
        )
        self.text(x, 449, "What we estimated", 16, COPPER, True)
        for i, line in enumerate(caveat):
            self.text(x, 485 + 26 * i, line, 15, INK)
        self.text(x, 546, "Car access assumed. Freight rules unknown.", 15, SLATE, True)
        self.text(x, 615, "Estimated lane connections", 19, MINT, True)
        # List entries before exits in either direction.
        rows = sorted(
            self.visible, key=lambda m: self.lanes[m.from_lane].role == "deck"
        )
        for i, move in enumerate(rows):
            y = 662 + i * 34
            self.text(x, y, label(self.lanes[move.from_lane]), 16, PAPER, True)
            self.text(x + 170, y, "→", 18, GOLD, True)
            self.text(x + 224, y, label(self.lanes[move.to_lane]), 16, PAPER, True)
        self.box(x, 798, 396, 1, SLATE)
        self.text(x, 832, "Use Check crossing to test for false turns.", 15, GOLD, True)

    def checks(self, x):
        routes = self.report["crossing_routes"]
        clear = not routes
        through = bool(self.report["path"])
        self.text(
            x,
            615,
            "Absent movement" if clear else "Unexpected route",
            19,
            MINT if clear else GOLD,
            True,
        )
        self.text(
            x, 670, f"{routes} / {self.report['crossing_checks']}", 32, PAPER, True
        )
        self.text(x, 713, "Routes between the deck and the local road", 15, PAPER)
        self.box(x, 750, 396, 1, SLATE)
        self.text(x, 788, "Shore to shore via D3", 16, MINT, True)
        self.text(
            x,
            832,
            "Connected through estimated ramps"
            if through
            else "No through route found",
            16,
            PAPER if through else GOLD,
            True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    ShoreWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
