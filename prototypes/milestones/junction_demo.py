"""Play two drives through the same junction with different guidance timing."""

import argparse
import json
import tkinter as tk

import junction as j
from demo_window import Anchor, fit_demo
from junction_study import Playback, comparison
from junction_view import BLUE, GOLD, JunctionView
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from trace_ids import new_session_id

WIDTH, HEIGHT = 1260, 744
PANEL = 590


class JunctionWindow:
    def __init__(self, root, seed=42, blocked=True):
        self.root = root
        self.seed = seed
        self.session = new_session_id()
        self.scale = fit_demo(root, WIDTH, HEIGHT, margin=(36, 110))
        self.speed = 2
        root.title("CitiesSpire  ·  Junction guidance")
        root.resizable(False, False)
        self.view = tk.Canvas(
            root,
            width=self.px(WIDTH),
            height=self.px(HEIGHT),
            bg=PAPER,
            highlightthickness=0,
        )
        self.view.pack(expand=True)
        self.maps = []
        for x in (26, 644):
            street = JunctionView(
                self.view,
                x * self.scale,
                130 * self.scale,
                PANEL / j.WIDTH * self.scale,
            )
            street.street()
            self.maps.append(street)
        self.playback = Playback(seed, blocked, self.session)
        self.monitor = start_for_window(self.playback.trace, window=self)
        self.timer = None
        self.view.bind("<Button-1>", self.click)
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Right>", lambda _: self.advance())
        for key, speed in enumerate((1, 2, 4), 1):
            root.bind(str(key), lambda _, n=speed: self.set_speed(n))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()

    def px(self, value):
        return round(value * self.scale)

    def box(self, x, y, w, h, fill):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline="",
            tags="motion",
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
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
            tags="motion",
        )

    def button(self, x, y, w, text, action, active=False):
        self.box(x, y, w, 36, MINT if active else "#21404c")
        self.label(
            x + w / 2, y + 17, text, 15, NAVY if active else PAPER, True, "center"
        )
        self.buttons.append((x, y, x + w, y + 36, action))

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        for left, top, right, bottom, action in self.buttons:
            if left <= x < right and top <= y < bottom:
                action()
                return

    def schedule(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.playback.running:
            self.timer = self.root.after(
                round(1000 / (j.STEPS * self.speed)), self.pulse
            )

    def pulse(self):
        self.timer = None
        self.playback.advance(1)
        self.draw()
        self.schedule()

    def toggle(self):
        if self.playback.complete:
            self.restart()
        self.playback.toggle()
        self.draw()
        self.schedule()

    def advance(self, steps: int | None = j.STEPS):
        self.playback.running = False
        self.playback.advance(steps)
        self.draw()
        self.schedule()

    def set_speed(self, n):
        self.speed = n
        self.draw()
        self.schedule()

    def restart(self, blocked=None):
        previous = self.playback
        previous.finish("restart")
        self.playback = Playback(
            self.seed, previous.blocked if blocked is None else blocked, self.session
        )
        self.draw()
        self.schedule()

    def close(self):
        self.playback.finish("window_close")
        self.schedule()
        self.monitor.set()
        self.root.destroy()

    def panel(self, x, street, frame, early):
        self.label(
            x, 100, "Early guidance" if early else "Late guidance", 23, INK, True
        )
        tick = j.EARLY_GUIDANCE if early else j.LATE_GUIDANCE
        self.label(x + PANEL, 101, f"Advice at tick {tick}", 16, MUTED, anchor="e")
        street.paint(frame)
        self.label(x, 487, frame["status"], 18, RUST if frame["missed"] else BLUE, True)
        self.box(x, 511, PANEL, 1, LINE)
        for dx, title, key in (
            (0, "Stopped time", "waiting"),
            (158, "Stopped now", "queued"),
            (295, "Finished", "completed"),
            (399, "Unfinished", "unfinished"),
            (516, "Missed", "missed"),
        ):
            value = frame[key]
            self.label(
                x + dx,
                541,
                f"{value:.2f}" if key == "waiting" else str(value),
                23,
                RUST if key == "missed" and value else TEAL,
                True,
            )
            self.label(x + dx, 568, title, 14, MUTED)

    def tip(self):
        p = self.playback
        if p.complete:
            return "The late driver left straight ahead. Lower stopped time can hide a missed turn."
        if p.step >= p.holds[1]:
            return "Early guidance secured a legal left turn. The other driver had to keep going straight."
        if p.step >= p.holds[0]:
            if p.pair.early["blocked"]:
                return "The truck let oncoming traffic pass. Now it needs room for its whole length beyond the box."
            if "leader_box_wait" in p.pair.early["events"]:
                return "The blockage has lifted. The truck still needs enough space for its whole length beyond the box."
            if "leader_yield" in p.pair.early["events"]:
                return "The truck must yield to oncoming traffic before it turns. Watch the striped box."
            return "The late driver ran out of room to change lanes. Watch the early driver wait for the truck to clear."
        return "Follow the blue car. It needs room to finish changing lanes before the solid line. Space plays or pauses both drives."

    def draw(self):
        p = self.playback
        self.buttons = []
        self.view.delete("motion")
        self.box(0, 0, WIDTH, 66, NAVY)
        for n, h in enumerate((17, 34, 24)):
            self.box(26 + 10 * n, 49 - h, 7, h, MINT)
        self.label(68, 32, "CitiesSpire", 23, PAPER, True)
        self.label(226, 32, "Junction guidance", 18, PAPER)
        self.label(
            461,
            32,
            "Complete" if p.complete else "Playing" if p.running else "Paused",
            16,
            GOLD,
            True,
        )
        self.label(572, 32, f"Tick {p.step / j.STEPS:.1f} / {j.TICKS}", 16, PAPER)
        self.button(
            724,
            15,
            107,
            "Replay" if p.complete else "Pause" if p.running else "Play",
            self.toggle,
            True,
        )
        for i, speed in enumerate((1, 2, 4)):
            self.button(
                842 + 54 * i,
                15,
                48,
                f"{speed}×",
                lambda n=speed: self.set_speed(n),
                speed == self.speed,
            )
        self.button(1016, 15, 97, "Restart", self.restart)
        self.button(1125, 15, 109, "Finish", lambda: self.advance(None))
        self.box(0, 63, WIDTH * p.step / (len(p.frames) - 1), 3, MINT)
        self.panel(26, self.maps[0], p.pair.early, True)
        self.panel(644, self.maps[1], p.pair.late, False)
        self.box(26, 594, 1208, 1, LINE)
        self.label(26, 622, self.tip(), 17, INK, True)
        self.label(
            26,
            654,
            f"Seed {self.seed}    ·    Same seven vehicles    ·    Stopped time in vehicle-ticks    ·    A legal straight exit counts as finished.",
            15,
            MUTED,
        )
        self.box(0, 684, WIDTH, 60, NAVY)
        self.label(26, 714, "North exit", 16, PAPER, True)
        self.button(
            135,
            696,
            204,
            f"Blocked until tick {j.RELEASE_TICK}",
            lambda: self.restart(True),
            p.blocked,
        )
        self.button(
            348, 696, 146, "Always open", lambda: self.restart(False), not p.blocked
        )
        self.label(514, 714, "Changing the exit resets both drives.", 14, PAPER)
        if not p.complete:
            self.button(931, 696, 132, "Step  +1", self.advance)
            self.button(
                1074, 696, 160, "Next stop  →", lambda: self.advance(j.TICKS * j.STEPS)
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--open", action="store_true", help="Keep the north exit open from the start"
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Print the comparison without a window or playtest messages",
    )
    args = parser.parse_args()
    if args.batch:
        frames = comparison(args.seed, not args.open)
        print(
            json.dumps(
                dict(
                    seed=args.seed,
                    ticks=j.TICKS,
                    initial_blockage=not args.open,
                    **frames[-1].summary(),
                )
            )
        )
        return
    root = tk.Tk()
    JunctionWindow(root, args.seed, not args.open)
    root.mainloop()


if __name__ == "__main__":
    main()
