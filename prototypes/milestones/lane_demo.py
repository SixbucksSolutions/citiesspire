"""Edit turn permissions and right of way on a two-way CitiesSpire junction."""

import argparse
import json
import tkinter as tk

from demo_window import Anchor, fit_demo
from first_flow import STEPS, TICKS
from first_network import NAMES, example
from lane_controls import ARMS, CONTROL, Rules, endpoints
from lane_study import LaneStudy, Scenario, preview, totals
from lane_view import (
    COLORS,
    JunctionView,
    movements,
)
from lane_view import (
    HEIGHT as MAP_H,
)
from lane_view import (
    WIDTH as MAP_W,
)
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL

WIDTH, HEIGHT = 1340, 836
HEADER = 64
GOLD = "#ffce68"
SLATE = "#21404c"
SOFT = "#e7eee9"


class LaneWindow:
    def __init__(self, root, seed=42, plan=None):
        self.root = root
        root.title("CitiesSpire  ·  Lane controls")
        root.resizable(False, False)
        self.scale = fit_demo(root, WIDTH, HEIGHT, margin=(36, 96))
        self.timer = None
        self.speed = 2
        self.active = "bridge"
        self.study = LaneStudy(seed, plan=plan)
        self.view = tk.Canvas(
            root,
            width=self.px(WIDTH),
            height=self.px(HEIGHT),
            bg=PAPER,
            highlightthickness=0,
        )
        self.view.pack(expand=True)
        scene = tk.Canvas(
            self.view,
            width=self.px(MAP_W),
            height=self.px(MAP_H),
            bg="#dde4c9",
            highlightthickness=0,
        )
        scene.place(x=0, y=self.px(HEADER))
        self.map = JunctionView(scene, self.scale, self.study.hub)
        scene.bind("<Button-1>", self.select_road)
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Right>", lambda _: self.skip(STEPS))
        root.bind("<Escape>", lambda _: self.act(self.study.discard))
        root.bind("<Return>", lambda _: self.apply())
        for key, speed in enumerate((1, 2, 4), 1):
            root.bind(str(key), lambda _, n=speed: self.set_speed(n))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.paint()
        self.reader = start_for_window(self.study.trace, window=self)

    def px(self, n):
        return round(n * self.scale)

    def box(self, x, y, w, h, color, outline=""):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=color,
            outline=outline,
        )

    def label(
        self,
        x,
        y,
        text,
        size=15,
        color=INK,
        bold=False,
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=text,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            fill=color,
        )

    def button(
        self, x, y, w, label, command, *, chosen=False, dark=False, h=36, color=MINT
    ):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if chosen:
            bg, fg = color, NAVY
        if command is None:
            bg, fg = ("#203a45", "#8aa0a9") if dark else ("#eef0eb", "#82938e")
        self.box(x, y, w, h, bg)
        self.label(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        if command:
            self.buttons.append((x, y, x + w, y + h, command))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for a, b, c, d, action in self.buttons:
            if a <= x < c and b <= y < d:
                action()
                return

    def select_road(self, event):
        key = self.map.approach_at(event.x / self.scale, event.y / self.scale)
        if key:
            self.select(key)

    def select(self, key):
        self.active = key
        self.paint()

    def schedule(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.study.running:
            self.timer = self.root.after(round(1000 / (STEPS * self.speed)), self.pulse)

    def pulse(self):
        self.timer = None
        self.act(lambda: self.study.advance(1))

    def act(self, command):
        command()
        self.paint()
        self.schedule()

    def stage(self, **changes):
        self.act(lambda: self.study.stage(**changes))

    def apply(self):
        if self.study.dirty and not self.study.draft.rules.errors():
            self.act(self.study.apply)

    def play(self):
        if not self.study.dirty:
            self.act(self.study.toggle)

    def skip(self, count=None):
        if not self.study.dirty:
            self.study.running = False
            self.act(lambda: self.study.advance(count))

    def set_speed(self, n):
        self.speed = n
        self.paint()
        self.schedule()

    def close(self):
        self.study.finish("window_close")
        self.schedule()
        self.reader.set()
        self.root.destroy()

    def header(self):
        p = self.study
        self.box(0, 0, WIDTH, HEADER, NAVY)
        for i, h in enumerate((17, 34, 24)):
            self.box(26 + i * 10, 49 - h, 7, h, MINT)
        self.label(68, 32, "CitiesSpire", 23, PAPER, True)
        self.label(224, 32, "Lane controls", 18, PAPER)
        state = (
            "Preview"
            if p.dirty
            else "Complete"
            if p.complete
            else "Playing"
            if p.running
            else "Paused"
        )
        self.label(388, 32, state, 16, GOLD, True)
        self.label(506, 32, f"Tick {p.step / STEPS:.1f} / {TICKS}", 16, PAPER)
        self.button(
            673,
            14,
            100,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play if not p.dirty else None,
            chosen=True,
            dark=True,
        )
        for i, n in enumerate((1, 2, 4)):
            self.button(
                785 + i * 54,
                14,
                48,
                f"{n}×",
                lambda n=n: self.set_speed(n),
                chosen=n == self.speed,
                dark=True,
            )
        more = not (p.dirty or p.complete)
        self.button(
            963,
            14,
            124,
            "Next stop",
            (lambda: self.skip(TICKS * STEPS)) if more else None,
            dark=True,
        )
        self.button(1097, 14, 96, "Finish", self.skip if more else None, dark=True)
        self.button(
            1203,
            14,
            113,
            "Restart",
            (lambda: self.act(p.restart)) if not p.dirty else None,
            dark=True,
        )
        self.box(0, 61, WIDTH * p.step / (TICKS * STEPS), 3, MINT)

    def editor(self):
        p = self.study
        draft = p.draft
        rules = draft.rules
        self.box(MAP_W, HEADER, WIDTH - MAP_W, HEIGHT - HEADER, PAPER)
        x = MAP_W + 24
        self.label(x, 102, "Junction rules", 26, INK, True)
        self.button(1193, 83, 122, "Auto rules", lambda: self.stage(rules=Rules()))
        self.label(x, 146, "Incoming road", 16, INK, True)
        self.label(1315, 146, "Select a road on the map", 14, MUTED, False, "e")
        for i, key in enumerate(ARMS):
            self.button(
                x + i * 157,
                164,
                150,
                NAMES[key],
                lambda a=key: self.select(a),
                chosen=key == self.active,
            )
        self.label(x, 227, "Right of way", 16, INK, True)
        for i, ctrl in enumerate(CONTROL):
            self.button(
                x + i * 157,
                246,
                150,
                ctrl.title(),
                lambda c=ctrl: self.stage(rules=rules.set_control(self.active, c)),
                chosen=rules.control(self.active) == ctrl,
            )
        self.label(x, 317, "Exit lane for each turn", 19, INK, True)
        self.label(
            x, 343, "1 = median lane       2 = curb lane       Off = no turn", 15, MUTED
        )
        keys = movements(self.active)
        self.label(x, 379, "From", 14, MUTED, True)
        for i, key in enumerate(keys):
            self.label(
                x + 187 + 190 * i,
                379,
                "To " + NAMES[endpoints(key)[1]],
                15,
                INK,
                True,
                "center",
            )
        for row, lane in enumerate((1, 2)):
            top = 398 + 46 * row
            self.box(x, top, 5, 36, COLORS[row])
            self.label(x + 14, top + 17, f"Lane {lane}", 16, INK, True)
            for i, key in enumerate(keys):
                for option in (0, 1, 2):
                    self.button(
                        x + 103 + 190 * i + 57 * option,
                        top,
                        53,
                        str(option) if option else "Off",
                        lambda k=key, n=lane, out=option: self.stage(
                            rules=rules.connect(k, n, out)
                        ),
                        chosen=option == rules.exit_lane(key, lane),
                        color=COLORS[row] if option else "#c5d3d1",
                    )
        invalid = bool(rules.errors())
        title, detail = preview(rules, p.requests)
        warning = invalid or rules.disconnected()
        self.box(x, 498, 464, 63, "#fbeadf" if warning else "#e3f2e9")
        self.label(x + 12, 516, title, 16, RUST if warning else TEAL, True)
        self.label(x + 12, 542, detail, 14, INK)
        self.button(
            x,
            576,
            203,
            "Apply & reset",
            self.apply if p.dirty and not invalid else None,
            chosen=True,
        )
        self.button(
            x + 213,
            576,
            122,
            "Discard",
            (lambda: self.act(p.discard)) if p.dirty else None,
        )
        self.button(
            x + 345,
            576,
            119,
            "Undo",
            (lambda: self.act(p.undo)) if p.history and not p.dirty else None,
        )
        self.box(x, 636, 464, 1, LINE)
        self.label(x, 665, "Test conditions", 18, INK, True)
        self.label(1314, 665, f"Seed {p.seed}", 14, MUTED, False, "e")
        for i, (name, key, choices) in enumerate(
            (
                ("Advice for car #3", "late", ("Early", "Late")),
                ("Bridge exit", "blocked", ("Open", "Fill exit")),
            )
        ):
            y = 689 + i * 48
            self.label(x, y + 17, name, 15, INK, True)
            for j, choice in enumerate(choices):
                self.button(
                    x + 180 + j * 145,
                    y,
                    139,
                    choice,
                    lambda k=key, v=bool(j): self.stage(**{k: v}),
                    chosen=getattr(draft, key) == bool(j),
                )
        self.label(
            x,
            803,
            f"Apply replays the same {len(p.requests)} trips from tick 0.",
            15,
            MUTED,
        )

    def status(self):
        p = self.study
        f = p.frame
        if p.dirty:
            return (
                "Preview only. Fix conflicting connections or discard the draft."
                if p.draft.rules.errors()
                else "Preview only. Apply to replay this layout, or discard to keep the current run."
            )
        if p.complete:
            if f["unserved"]:
                return f"{f['unserved']} trips lost their route. Check the planned connections on each incoming road."
            if f["missed"]:
                return "Car #3 missed I-280. Connect its incoming lane to I-280 and try again."
            if p.case.late:
                return "Car #3 had a legal route to I-280. Check the change in wait and spillback."
            return "Try Late advice for car #3, then Apply & reset. Compare the same trips below."
        if p.holds.get(p.step) == "change":
            return "Car #3 finished changing lanes before the stop line. Follow the yellow outline."
        if p.holds.get(p.step) == "full":
            return "The bridge exit is full. Drivers heading there must wait outside the striped box."
        if p.holds.get(p.step) == "miss":
            return (
                "Car #3 cannot reach I-280 from this lane. It must continue to US-101."
            )
        if p.holds.get(p.step) == "rear":
            return f"Vehicle #{f['owner']} still owns the crossing until its rear clears the box."
        if not p.step:
            return "Play to follow car #3, or edit an incoming road. The dotted lines measure spillback."
        if f["spilling"]:
            return "A stopped queue has reached a dotted detector line upstream of the junction."
        return "White cars and gold trucks follow the lane arrows. One vehicle may cross at a time."

    def board(self):
        p = self.study
        self.box(0, 600, MAP_W, 236, NAVY)
        self.label(22, 627, self.status(), 16, PAPER, True)
        self.box(22, 650, MAP_W - 44, 1, SLATE)
        self.label(22, 677, f"{len(p.requests)} trips", 16, MINT, True)
        columns = (
            ("Exited", "completed"),
            ("Arrived", "successful"),
            ("Left", "unfinished"),
            ("No route", "unserved"),
            ("Missed", "missed"),
            ("Wait", "waiting"),
            ("Spillback", "spillback"),
        )
        for i, (title, _) in enumerate(columns):
            self.label(198 + i * 99, 677, title, 14, PAPER, True, "e")
        for row, frame in enumerate((p.previous, p.frame)):
            y = 710 + row * 35
            color = MINT if row else "#b1c8c9"
            self.label(
                22,
                y,
                "Active" if row and p.dirty else "Now" if row else "Before",
                16,
                color,
                True,
            )
            for i, (_, field) in enumerate(columns):
                val = frame[field] if frame else None
                txt = (
                    "—"
                    if val is None
                    else f"{val:.2f}"
                    if field in ("spillback", "waiting")
                    else str(val)
                )
                self.label(198 + i * 99, y, txt, 18, color, True, "e")
        self.label(
            22,
            781,
            "Arrived = correct destination. Left includes scheduled trips. Wait uses vehicle-ticks.",
            14,
            PAPER,
        )
        self.label(
            22,
            808,
            "Spillback counts ticks with a stopped queue extending to a detector. Before uses the same tick.",
            14,
            PAPER,
        )

    def paint(self):
        self.view.delete("all")
        self.buttons = []
        self.map.paint(self.study, self.active)
        self.header()
        self.editor()
        self.board()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Compare lane and control scenarios in JSON",
    )
    args = parser.parse_args()
    if args.batch:
        hub = example(True).hub
        cases = {
            "auto": Scenario(),
            "late": Scenario(late=True),
            "connected": Scenario(Rules().connect("to_i280", 1, 1), late=True),
            "closed": Scenario(Rules().connect("to_i280", 2, 0)),
            "stop": Scenario(Rules().set_control("bridge", "stop")),
            "blocked": Scenario(blocked=True),
        }
        print(
            json.dumps(
                {
                    "seed": args.seed,
                    "hub": hub,
                    "ticks": TICKS,
                    "cases": {
                        name: totals(case.run(args.seed, hub)[-1])
                        for name, case in cases.items()
                    },
                }
            )
        )
        return
    root = tk.Tk()
    LaneWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
