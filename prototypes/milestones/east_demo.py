"""Eastbound crossing. Follow two gateway trips across an unbroken simulation."""

import argparse
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from demo_window import Anchor, fit_demo
from east_flow import STEPS
from east_playback import Playback
from east_study import Study, verify
from east_view import EastView
from playtest_watch import start_for_window
from replay_demo import INK, MINT, MUTED, NAVY, PAPER, TEAL

W, H = 1320, 874
SLATE = "#244652"
SOFT = "#deebe6"
WASH = "#eef3ee"
GOLD = "#ffcb73"
BLUE = "#316892"
CAMERAS = (
    ("follow", "Follow"),
    ("approach", "Approach"),
    ("deck", "Bridge"),
    ("receiving", "Far shore"),
    ("overview", "Overview"),
)
LOCATIONS = {"approach": "Approach", "deck": "Bridge deck", "receiving": "Far shore"}


def position(frame, slot):
    return next((v for v in frame["vehicles"] if v["slot"] == slot), None)


def place(body, out, step):
    if body is None:
        return (
            "Arrived"
            if out["exit_step"] is not None and step >= out["exit_step"]
            else "Awaiting entry"
        )
    if len(body["lanes"]) > 1:
        return "Merging"
    return LOCATIONS[body["segment"]]


def between(current, following, fraction):
    """Smooth presentation only. Compare the committed frames in telemetry."""
    bodies = {v["slot"]: v for v in following["vehicles"]}
    result = []
    for v in current["vehicles"]:
        other = bodies.get(v["slot"])
        if other:
            v = {
                **v,
                **{
                    axis: v[axis] + fraction * (other[axis] - v[axis])
                    for axis in ("x", "y")
                },
            }
        result.append(v)
    return {**current, "vehicles": result}


class EastWindow:
    """Camera selection is local to this view and the diagnostic event stream."""

    def __init__(self, root, seed=42, *, directory=None, study=None):
        self.root = root
        root.title("CitiesSpire  ·  Eastbound")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.map = EastView(self.view, self.scale)
        self.buttons = []
        self.timer = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.directory = directory
        self.reader = None
        self.speed = 2
        self.anchor = 0.0
        self.checking = False
        self.status = "Compare every step"
        self.view.bind("<Button-1>", self.click)
        self.view.bind(
            "<Motion>",
            lambda e: self.view.configure(cursor="hand2" if self.target(e) else ""),
        )
        root.protocol("WM_DELETE_WINDOW", self.close)
        if study is None:
            self.box(0, 0, W, H, NAVY)
            self.text(64, 359, "CitiesSpire   /   Eastbound", 34, MINT, True)
            self.text(64, 423, "Tracing a car and a truck across the bay…", 21, PAPER)
            self.wait(self.pool.submit(Study, seed), self.ready)
        else:
            self.ready(study)

    def wait(self, future, done):
        if not future.done():
            self.root.after(40, self.wait, future, done)
            return
        try:
            result = future.result()
        except Exception as exc:
            self.status = f"Failed · {type(exc).__name__}"
            self.checking = False
            if self.reader is None:
                self.text(64, 478, self.status, 18, GOLD, True)
            else:
                self.draw()
            raise
        done(result)

    def ready(self, study):
        self.study = study
        self.p = Playback(study, self.directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.root.bind("<space>", lambda _: self.play())
        self.root.bind("<Left>", lambda _: self.seek(self.p.step - 1))
        self.root.bind("<Right>", lambda _: self.seek(self.p.step + 1))
        self.draw()

    def px(self, n):
        return round(n * self.scale)

    def box(self, x, y, w, h, color):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=color,
            outline="",
        )

    def text(self, x, y, s, size=15, color=INK, bold=False, anchor: Anchor = "w"):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=s,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), "bold" if bold else "normal"),
        )

    def button(self, x, y, w, label, fn, *, active=False, dark=False):
        fill, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            fill, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, 36, fill)
        self.text(x + w / 2, y + 17, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + 36, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (fn for a, b, c, d, fn in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        if fn := self.target(event):
            fn()

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def close(self):
        self.stop()
        if self.reader is not None:
            self.p.close()
            self.reader.set()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    def follow(self, slot):
        self.p.follow(slot)
        self.draw()

    def look(self, camera):
        self.p.look(camera)
        self.draw()

    def seek(self, step):
        self.stop()
        self.p.seek(max(0, min(step, self.p.end)))
        self.draw()

    def play(self):
        self.stop()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(25, self.pulse)

    def rate(self, speed):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / speed
        self.speed = speed
        self.draw()

    def pulse(self):
        self.timer = None
        elapsed = (time.perf_counter() - self.anchor) * self.speed * STEPS
        if elapsed >= 1:
            self.anchor += int(elapsed) / (self.speed * STEPS)
            self.p.seek(self.p.step + int(elapsed), guided=True)
            self.draw()
        else:
            following = self.study.at(self.p.step + 1)
            self.draw_map(between(self.p.current, following, elapsed))
        if self.p.running:
            self.timer = self.root.after(25, self.pulse)

    def check(self):
        if self.checking:
            return
        if self.p.running:
            self.play()
        path = self.p.trace.turn_path
        if path is None or self.p.trace.turn_error:
            self.status = "Recording unavailable"
            self.draw()
            return
        self.checking = True
        self.status = "Checking headless run…"
        self.draw()
        self.wait(
            self.pool.submit(verify, self.study, recorded_path=path), self.checked
        )

    def checked(self, proof):
        self.checking = False
        self.status = (
            f"{proof['matched']}/{proof['total']} records matched"
            if proof["passed"]
            else f"First difference at {proof['matched']}"
        )
        self.p.checked(proof)
        self.draw()

    def draw_map(self, frame):
        self.view.delete("crossing")
        self.map.draw(frame, slot=self.p.slot, camera=self.p.camera)

    def draw(self):
        self.view.delete("all")
        self.buttons.clear()
        self.header()
        self.draw_map(self.p.current)
        self.timeline()
        self.inspector()

    def header(self):
        p = self.p
        tr = self.study.trial
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 25)):
            self.box(22 + i * 10, 48 - h, 7, h, MINT)
        self.text(62, 31, "CitiesSpire", 22, PAPER, True)
        self.text(207, 31, "Eastbound", 18, MINT)
        self.text(
            331,
            31,
            "Running" if p.running else "Complete" if p.complete else "Paused",
            15,
            GOLD,
            True,
        )
        self.text(427, 31, f"Step {p.step} / {p.end}", 15, PAPER)
        self.button(
            570,
            14,
            83,
            "Pause" if p.running else "Replay" if p.complete else "Play",
            self.play,
            active=True,
            dark=True,
        )
        for i, s in enumerate((1, 2, 4)):
            self.button(
                665 + i * 48,
                14,
                42,
                f"{s}×",
                lambda s=s: self.rate(s),
                active=self.speed == s,
                dark=True,
            )
        for x, w, label, t in (
            (822, 66, "Start", 0),
            (894, 69, "Yield", tr.yield_step),
            (969, 78, "Merge", tr.merge_step),
            (1053, 94, "Midspan", tr.deck_step),
            (1153, 66, "Exit", tr.receive_step),
            (1225, 72, "Final", p.end),
        ):
            self.button(
                x, 14, w, label, lambda t=t: self.seek(t), active=t == p.step, dark=True
            )
        self.box(0, 62, W * p.step / p.end, 2, MINT)
        self.box(0, 64, W, 62, WASH)
        self.text(22, 95, "Vehicle", 15, MUTED, True)
        for i, (label, x) in enumerate((("Car #0", 98), ("Truck #1", 219))):
            self.button(
                x, 77, 113, label, lambda i=i: self.follow(i), active=i == p.slot
            )
        self.text(388, 95, "Camera", 15, MUTED, True)
        for i, (camera, label) in enumerate(CAMERAS):
            self.button(
                469 + i * 130,
                77,
                121,
                label,
                lambda camera=camera: self.look(camera),
                active=p.camera == camera,
            )
        self.text(1296, 95, f"Seed {self.study.seed}", 15, MUTED, True, "e")

    def timeline(self):
        p = self.p
        tr = self.study.trial
        self.box(0, 555, 840, 319, PAPER)
        self.text(22, 585, "From ramp to far shore", 21, INK, True)
        self.text(
            815,
            585,
            f"Bay Bridge   /   Eastbound   ·   {STEPS} steps per tick",
            15,
            MUTED,
            False,
            "e",
        )
        self.box(22, 612, 793, 31, NAVY)
        for x, label in (
            (36, "Live trip"),
            (174, "Segment"),
            (323, "Lane"),
            (418, "Position"),
            (538, "Speed"),
            (655, "Entered deck"),
            (764, "Exit"),
        ):
            self.text(x, 627, label, 13, PAPER, True)
        for slot, label in ((0, "Car #0"), (1, "Truck #1")):
            y = 643 + 44 * slot
            body = position(p.current, slot)
            out = tr.outcomes[slot]
            here = p.slot == slot
            self.box(22, y, 793, 44, SOFT if here else WASH)
            if here:
                self.box(22, y, 4, 44, TEAL)
            line = " + ".join(str(n) for n in body["lanes"]) if body else "—"
            x = f"{body['x']:,.1f}" if body else "—"
            speed = f"{body['speed'] * STEPS:.1f}" if body else "—"
            for pos, v in (
                (36, label),
                (174, place(body, out, p.step)),
                (323, line),
                (418, x),
                (538, speed),
                (655, stamp(out["deck_step"], p.step)),
                (764, stamp(out["exit_step"], p.step)),
            ):
                self.text(pos, y + 21, v, 15, TEAL if here and pos == 36 else INK, here)
        self.text(
            22,
            752,
            "Positions in map units   ·   Speed per tick   ·   Entry and exit in steps   ·   Exit requires rear clearance",
            14,
            MUTED,
        )
        self.box(22, 779, 793, 73, WASH)
        counts = p.current["counts"]
        self.text(
            40,
            799,
            f"{counts['completed']} of {len(tr.requests)} trips complete    ·    {counts['queued']} waiting    ·    {counts['offmap']} off map",
            15,
            TEAL,
            True,
        )
        hint = {
            0: "Play to see the feeder car look for a gap beside the truck.",
            tr.yield_step: "The car needs a larger gap. Play to see it take both lanes.",
            tr.merge_step: "The car holds lanes 3 and 2. Select Far shore, then Play to follow it off camera.",
            tr.deck_step: "Both trips are on the bridge. Switch cameras at this step to compare their positions.",
            tr.receive_step: "The car reached the receiving road. Final jumps to the last exit.",
            p.end: "Check replay compares the recorded trip with a fresh headless run.",
        }.get(
            p.step,
            "Change camera without interrupting the run. Arrow keys move one step at a time.",
        )
        self.text(40, 828, hint, 15, INK)

    def inspector(self):
        p = self.p
        body = position(p.current, p.slot)
        tr = self.study.trial
        out = tr.outcomes[p.slot]
        tag = "Car #0" if p.slot == 0 else "Truck #1"
        self.box(840, 555, 480, 319, NAVY)
        self.text(
            864, 585, tag + "    /    " + place(body, out, p.step), 19, MINT, True
        )
        self.text(
            1296,
            585,
            f"Tick {p.tick}  +  {p.step % STEPS}/{STEPS}",
            14,
            PAPER,
            False,
            "e",
        )
        self.text(864, 621, out["id"], 14, PAPER)
        self.box(864, 644, 432, 1, SLATE)
        lane_id = body["lane_id"] if body else "—"
        self.text(864, 667, "Front lane ID", 14, MINT, True)
        self.text(864, 693, lane_id, 14, PAPER)
        for i, (label, t) in enumerate(
            (
                ("Enter", out["entry_step"]),
                ("Deck", out["deck_step"]),
                ("Far shore", out["receive_step"]),
                ("Exit", out["exit_step"]),
            )
        ):
            x = 864 + i * 111
            reached = t is not None and p.step >= t
            self.box(x, 719, 98, 3, MINT if reached else SLATE)
            self.text(x, 741, label, 13, PAPER, True)
            self.text(x, 771, stamp(t, p.step), 18, MINT if reached else PAPER, True)
        self.button(
            864,
            813,
            150,
            "Check replay",
            self.check,
            active=not self.checking,
            dark=True,
        )
        self.text(
            1296,
            831,
            self.status,
            14,
            GOLD if "difference" in self.status else PAPER,
            True,
            "e",
        )


def stamp(step, current):
    return str(step) if step is not None and step <= current else "—"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    EastWindow(root, args.seed)
    root.mainloop()


if __name__ == "__main__":
    main()
