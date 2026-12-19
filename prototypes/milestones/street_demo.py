"""Street lab: preview truck access and building impacts before changing a block."""

import argparse
import time
import tkinter as tk
from collections import Counter
from pathlib import Path

from demo_window import Anchor, fit_demo
from path_demo import display_frame, fmt
from playtest_watch import start_for_window
from replay_demo import INK, LINE, MINT, MUTED, NAVY, PAPER, RUST, TEAL
from street_catalog import KEYS, PARCELS, ROW
from street_playback import Playback
from street_study import BYPASSES, Editor, verify
from street_view import StreetView

W, H = 1320, 874
SLATE = "#244652"
SOFT = "#deebe6"
WASH = "#eef3ee"
GOLD = "#ffcb73"
AMBER = "#fff0d6"
NAMES = {
    "base": "Original",
    "local": "Local trucks",
    "wide": "Four lanes",
    "custom": "Custom JSON",
}
BANDS = {
    "travel": SLATE,
    "sidewalk": "#ced6d1",
    "bike": "#8bcab5",
    "median": "#b5ce86",
    "shoulder": "#94a5ae",
}
LABELS = {"sidewalk": "Walk", "bike": "Bike", "median": "Median", "shoulder": "Edge"}


def itinerary(study, slot):
    path = study.access[slot]
    if not path:
        return "No legal route"
    middle = next((v for v in path if v in study.display_links), None)
    if middle is None:
        return "Outside this block"
    direction = "A → B" if middle.startswith("ab") else "B → A"
    name = "Bypass" if middle in BYPASSES else f"Lane {middle.upper()}"
    return f"{name}   ·   {direction}"


class StreetWindow:
    """A preview is a separate trial. Only Apply starts a new recorded run."""

    def __init__(self, root, seed=42, *, custom=None, directory=None):
        self.root = root
        root.title("CitiesSpire  ·  Street lab")
        self.scale = fit_demo(root, W, H)
        root.resizable(False, False)
        self.view = tk.Canvas(
            root, width=self.px(W), height=self.px(H), bg=PAPER, highlightthickness=0
        )
        self.view.pack(expand=True)
        self.editor = Editor(seed, custom)
        self.p = Playback(self.editor.active, directory)
        self.reader = start_for_window(self.p.trace, window=self)
        self.map = StreetView(self.view, self.scale, self.select_parcel)
        self.map.canvas.place(x=0, y=self.px(121))
        self.parcel = None
        self.preview_slot = self.p.slot
        self.timer = None
        self.proof = None
        self.error = None
        self.speed = 2
        self.buttons = []
        self.view.bind("<Button-1>", self.click)
        self.view.bind("<Motion>", self.hover)
        root.bind("<space>", lambda _: self.play())
        root.bind("<Left>", lambda _: self.seek(self.p.tick - 1))
        root.bind("<Right>", lambda _: self.seek(self.p.tick + 1))
        root.bind("<Escape>", lambda _: self.cancel())
        for i, n in enumerate((1, 2, 4), 1):
            root.bind(str(i), lambda _, rate=n: self.rate(rate))
        root.protocol("WM_DELETE_WINDOW", self.close)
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

    def button(self, x, y, w, label, fn, *, active=False, dark=False, h=36):
        bg, fg = (SLATE, PAPER) if dark else (SOFT, INK)
        if active:
            bg, fg = (MINT, NAVY) if dark else (TEAL, PAPER)
        self.box(x, y, w, h, bg)
        self.text(x + w / 2, y + h / 2 - 1, label, 15, fg, True, "center")
        self.buttons.append((x, y, x + w, y + h, fn))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (fn for a, b, c, d, fn in self.buttons if a <= x < c and b <= y < d), None
        )

    def click(self, event):
        fn = self.target(event)
        if fn:
            fn()

    def hover(self, event):
        self.view.configure(cursor="hand2" if self.target(event) else "")

    def stop_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def pause(self):
        self.stop_timer()
        if self.p.running:
            self.p.toggle()

    def close(self):
        self.stop_timer()
        self.p.finish("window_close")
        self.reader.set()
        self.root.destroy()

    def preview(self, key, bypass):
        self.pause()
        if self.editor.pending is None:
            self.preview_slot = self.p.slot
        self.error = None
        self.parcel = None
        if (key, bypass) == (
            self.editor.active.key,
            self.editor.active.bypass,
        ) and key != "custom":
            self.cancel()
            return
        try:
            self.editor.preview(key, bypass)
        except OSError, ValueError, OverflowError, RecursionError:
            self.editor.cancel()
            self.error = "Cannot load definition. Check the JSON file."
        self.draw()

    def cancel(self):
        self.editor.cancel()
        self.parcel = self.error = None
        self.draw()

    def apply(self):
        if self.editor.pending is None:
            return
        self.stop_timer()
        self.proof = self.error = None
        self.p.start(self.editor.apply())
        if self.p.slot != self.preview_slot:
            self.p.follow(self.preview_slot)
        self.draw()

    def select_parcel(self, identity):
        self.parcel = None if self.parcel == identity else identity
        self.draw()

    @property
    def slot(self):
        return self.preview_slot if self.editor.pending is not None else self.p.slot

    def follow(self, step=1, *, local=False):
        study = self.editor.shown
        slots = study.local if local else study.crossing or study.slots["all"]
        if slots:
            idx = (
                slots.index(self.slot)
                if self.slot in slots
                else (-1 if step > 0 else 0)
            )
            chosen = slots[(idx + step) % len(slots)]
            if self.editor.pending is not None:
                self.preview_slot = chosen
            else:
                self.p.follow(chosen)
        self.draw()

    def play(self):
        if self.editor.pending is not None:
            return
        self.stop_timer()
        self.p.toggle()
        self.anchor = time.perf_counter()
        self.draw()
        if self.p.running:
            self.timer = self.root.after(28, self.pulse)

    def rate(self, speed):
        if self.p.running:
            now = time.perf_counter()
            self.anchor = now - (now - self.anchor) * self.speed / speed
        self.speed = speed
        self.draw()

    def pulse(self):
        self.timer = None
        elapsed = (time.perf_counter() - self.anchor) * self.speed
        if elapsed >= 1:
            self.anchor += int(elapsed) / self.speed
            self.p.seek(self.p.tick + int(elapsed), guided=True)
            self.draw()
        else:
            self.draw_map(display_frame(self.p.arm, self.p.tick, elapsed))
        if self.p.running:
            self.timer = self.root.after(28, self.pulse)

    def seek(self, tick):
        if self.editor.pending is not None:
            return
        self.stop_timer()
        self.p.seek(tick)
        self.draw()

    def check(self):
        if self.editor.pending is not None:
            return
        self.pause()
        self.proof = "Checking all turns…"
        self.draw()
        self.root.update_idletasks()
        try:
            total = verify(self.editor.active)
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            self.proof = (
                str(exc)
                if str(exc).startswith("Mismatch at tick ")
                else "Replay unavailable"
            )
            self.p.record_check(None)
        else:
            self.proof = f"{total} records matched"
            self.p.record_check(total)
        self.draw()

    def draw_map(self, frame):
        s = self.editor.shown
        preview = self.editor.pending is not None
        self.map.draw(
            s.street,
            frame if not preview else s.arm.frames[0],
            preview=preview,
            slot=self.slot,
            bypass=s.bypass,
            selected=self.parcel,
        )

    def draw(self):
        self.buttons = []
        self.view.delete("all")
        s = self.editor.shown
        preview = self.editor.pending is not None
        self.header(s, preview)
        self.draw_map(self.p.current)
        self.section(s)
        self.comparison(s)
        self.box(852, 64, W - 852, H - 64, WASH)
        self.box(852, 64, 1, H - 64, LINE)
        self.land(s, preview)
        self.inspector(s, preview)
        self.traffic(s, preview)

    def header(self, s, preview):
        p = self.p
        self.box(0, 0, W, 64, NAVY)
        for i, h in enumerate((17, 33, 24)):
            self.box(23 + i * 10, 48 - h, 7, h, MINT)
        self.text(66, 31, "CitiesSpire", 23, PAPER, True)
        self.text(217, 32, "Street lab", 19, MINT)
        if preview:
            self.text(370, 31, "Preview only", 18, GOLD, True)
            self.text(
                542,
                31,
                f"{NAMES[self.editor.active.key]} paused at tick {p.tick}. Apply or cancel in the right panel.",
                16,
                PAPER,
            )
        else:
            self.text(
                352,
                31,
                "Running" if p.running else "Complete" if p.complete else "Paused",
                16,
                GOLD,
                True,
            )
            self.text(464, 31, f"Tick {p.tick} / {p.end}", 16, PAPER)
            self.button(
                620,
                14,
                100,
                "Pause" if p.running else "Replay" if p.complete else "Play",
                self.play,
                dark=True,
                active=True,
            )
            for i, n in enumerate((1, 2, 4)):
                self.button(
                    733 + 59 * i,
                    14,
                    51,
                    f"{n}×",
                    lambda rate=n: self.rate(rate),
                    dark=True,
                    active=self.speed == n,
                )
            for x, w, label, tick in (
                (924, 80, "Start", 0),
                (1015, 158, f"Peak queue   {s.peak}", s.peak),
                (1184, 110, "Final", p.end),
            ):
                self.button(
                    x,
                    14,
                    w,
                    label,
                    lambda t=tick: self.seek(t),
                    dark=True,
                    active=tick == p.tick and tick > 0,
                )
        self.box(0, 64, 852, 57, WASH)
        for i, key in enumerate(KEYS):
            self.button(
                20 + i * 153,
                74,
                145,
                NAMES[key],
                lambda k=key: self.preview(k, self.editor.shown.bypass),
                active=key == s.key,
            )
        self.button(
            654,
            74,
            176,
            "Close bypass" if s.bypass else "Open bypass",
            lambda: self.preview(s.key, not s.bypass),
        )

    def section(self, s):
        self.text(23, 591, "Street section", 18, INK, True)
        self.text(
            186,
            591,
            f"{s.street.width:g} m   ·   {len(s.street.lanes)} travel lanes    /    {ROW} m existing right-of-way",
            14,
            MUTED,
        )
        self.text(829, 591, "North → south", 13, TEAL, True, "e")
        x = 23
        for part in s.street.parts:
            width = 806 * part.width / s.street.width
            travel = part.kind == "travel"
            bg = BANDS[part.kind]
            if travel and part.access == "local":
                bg = TEAL
            self.box(x, 613, width - 0.5 if width > 1 else width, 50, bg)
            if width >= 35:
                label = LABELS.get(
                    part.kind,
                    ("← " if part.direction == "west" else "→ ") + part.key.upper(),
                )
                if width >= 63:
                    self.text(
                        x + width / 2,
                        627,
                        label,
                        13,
                        PAPER if travel else INK,
                        True,
                        "center",
                    )
                self.text(
                    x + width / 2,
                    646 if width >= 63 else 638,
                    f"{part.width:g} m",
                    12,
                    PAPER if travel else INK,
                    False,
                    "center",
                )
            x += width
        self.text(
            24,
            679,
            "Teal lanes allow cars and local deliveries. Bike lanes and sidewalks reserve space only.",
            13,
            MUTED,
        )

    def comparison(self, s):
        self.box(22, 696, 808, 1, LINE)
        self.text(23, 719, "Full-run comparison", 17, INK, True)
        self.text(
            828,
            719,
            "vs. original   ·   Times in ticks   ·   Gains count paired trips only",
            14,
            MUTED,
            False,
            "e",
        )
        self.box(22, 740, 808, 25, NAVY)
        columns = (
            (189, "Done"),
            (243, "Left"),
            (321, "No route"),
            (413, "Detours"),
            (503, "Faster"),
            (585, "Slower"),
            (693, "Mean"),
            (816, "Net saved"),
        )
        for x, label in columns:
            self.text(x, 752, label, 13, PAPER, True, "e")
        self.text(35, 752, "Traffic", 13, PAPER, True)
        for i, g in enumerate(s.groups.values()):
            y = 767 + i * 25
            r = g["plan"]
            if i != 1:
                self.box(22, y, 808, 24, SOFT if i == 2 else WASH)
            self.text(35, y + 12, ("Cars", "Trucks", "All")[i], 14, INK, True)
            values = (
                f"{r['completed']} / {r['requested']}",
                r["unfinished"],
                r["unserved"],
                r["detours"],
                g["faster"],
                g["slower"],
                fmt(r["mean"]),
                f"{g['net_saved']:+d}" if g["paired"] else "—",
            )
            for (x, _), v in zip(columns, values, strict=True):
                color = (
                    RUST
                    if (x == 321 and v) or (x == 816 and g["net_saved"] < 0)
                    else TEAL
                    if x == 816
                    else INK
                )
                self.text(x, y + 12, str(v), 14, color, i == 2, "e")
        self.text(
            23,
            855,
            "Left = unfinished    ·    No route = trip couldn’t start    ·    Mean includes waiting for completed trips",
            13,
            MUTED,
        )

    def land(self, s, preview):
        self.text(
            879, 94, "Street preview" if preview else "Current street", 20, INK, True
        )
        self.text(1293, 94, f"Seed {s.seed}", 14, MUTED, True, "e")
        label = " ".join(s.street.name.split())
        if s.key == "custom" and len(label) > 23:
            label = label[:22] + "…"
        self.text(879, 131, label, 17, TEAL, True)
        for x, n, label in (
            (879, s.affected, "Lots touched"),
            (1017, s.removed, "Buildings lost"),
            (1155, f"{s.impact.extra_area:g} m²", "New land"),
        ):
            self.text(x, 176, str(n), 23, RUST if x == 1017 and n else INK, True)
            self.text(x, 204, label, 14, MUTED)
        if self.parcel:
            parcel = next(p for p in PARCELS if p.id == self.parcel)
            lost = parcel in s.impact.removed
            side = "North" if parcel.lot[1] < 0 else "South"
            result = (
                ("Would remove" if preview else "Removed")
                if lost
                else "Land only"
                if parcel in s.impact.affected
                else "Clear"
            )
            self.text(
                879,
                241,
                f"{side} lot {PARCELS.index(parcel) % 7 + 1}   ·   {parcel.use}   ·   {result}",
                15,
                RUST if lost else TEAL,
                True,
            )
        elif s.removed:
            uses = Counter(p.use for p in s.impact.removed)
            self.text(
                879,
                241,
                "Lost buildings   ·   "
                + "   ".join(f"{use} {n}" for use, n in sorted(uses.items())),
                14,
                RUST,
                True,
            )
        else:
            self.text(
                879, 241, "No demolition. Click a parcel to inspect its use.", 15, MUTED
            )
        if preview:
            self.box(868, 263, 436, 89, AMBER)
            self.text(
                879,
                281,
                "Review red marks. Applying restarts at tick 0."
                if s.removed
                else "Applying starts a new run with identical trips.",
                14,
                INK,
                True,
            )
            self.button(880, 302, 205, "Apply plan", self.apply, active=True)
            self.button(1098, 302, 194, "Cancel", self.cancel)
        else:
            self.box(868, 263, 436, 89, SOFT)
            self.text(
                881,
                287,
                self.error or "Each plan starts from the original block.",
                15,
                RUST if self.error else TEAL,
                True,
            )
            self.text(
                881, 321, "Choose a plan above the map to preview changes.", 15, INK
            )

    def inspector(self, s, preview):
        slot = self.slot
        t = s.by_slot[slot]
        self.box(879, 373, 413, 1, LINE)
        self.text(
            879, 399, "Access preview" if preview else "Follow a trip", 18, INK, True
        )
        self.button(1192, 383, 46, "‹", lambda: self.follow(-1), h=32)
        self.button(1246, 383, 46, "›", self.follow, h=32)
        kind = (
            "Local delivery"
            if t["local"]
            else "Through truck"
            if t["kind"] == "truck"
            else "Car"
        )
        self.text(879, 440, f"{kind}  #{slot}", 16, INK, True)
        if s.local:
            self.button(
                1127, 426, 165, "Follow delivery", lambda: self.follow(local=True), h=31
            )
        self.text(
            879, 477, itinerary(s, slot), 17, TEAL if s.access[slot] else RUST, True
        )
        a, b = s.base.outcomes[slot], s.arm.outcomes[slot]

        def result(out):
            return (
                f"{out['travel']} ticks"
                if out["status"] == "completed"
                else "No route"
                if out["status"] == "unserved"
                else "Unfinished"
            )

        self.text(879, 511, f"Original   {result(a)}", 15, MUTED)
        self.text(1095, 511, f"Plan   {result(b)}", 15, INK, True)
        count = len(s.local)
        local_kept = sum(bool(s.access[k]) for k in s.local)
        self.text(
            879,
            544,
            f"Local truck access    {local_kept} / {count}    ·    Bypass {'open' if s.bypass else 'closed'}",
            14,
            MUTED,
        )
        self.text(
            879, 572, "Cyan outline tracks the trip while on this block.", 14, MUTED
        )

    def traffic(self, s, preview):
        g = s.groups["all"]
        self.box(853, 597, W - 853, H - 597, NAVY)
        self.text(
            879, 626, "Plan outcome" if preview else "Live traffic", 18, MINT, True
        )
        self.text(
            1293,
            626,
            "Full run" if preview else f"Tick {self.p.current['tick']}",
            14,
            PAPER,
            False,
            "e",
        )
        c = s.arm.frames[-1]["counts"] if preview else self.p.current["counts"]
        stats = (
            (
                ("completed", "Arrived"),
                ("detours", "Detoured"),
                ("unserved", "No route"),
            )
            if preview
            else (
                ("completed", "Arrived"),
                ("queued", "Stopped"),
                ("unserved", "No route"),
            )
        )
        for i, (key, label) in enumerate(stats):
            x = 879 + i * 143
            self.text(
                x,
                668,
                str(c[key]),
                24,
                GOLD if key == "unserved" and c[key] else PAPER,
                True,
            )
            self.text(x, 696, label, 14, MINT)
        self.box(879, 720, 413, 1, SLATE)
        self.text(
            879,
            747,
            f"Mean trip    {fmt(g['base']['mean'])} → {fmt(g['plan']['mean'])} ticks    ·    {g['paired']} paired",
            15,
            PAPER,
            True,
        )
        self.text(
            879,
            778,
            f"Total wait    {g['base']['waiting']:,} → {g['plan']['waiting']:,} vehicle-ticks",
            15,
            PAPER,
        )
        if preview:
            self.text(
                879, 825, "Simulation paused. Apply or cancel above.", 16, GOLD, True
            )
        else:
            self.button(
                879, 806, 160, "Check replay", self.check, active=True, dark=True
            )
            self.text(
                1290,
                824,
                self.proof or "Selected street  ·  All turns",
                14,
                GOLD if self.proof else PAPER,
                True,
                "e",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--custom", type=Path, help="Replacement JSON for the Custom tab"
    )
    parser.add_argument("--minimized", action="store_true")
    args = parser.parse_args()
    root = tk.Tk()
    if args.minimized:
        root.iconify()
    StreetWindow(root, args.seed, custom=args.custom)
    root.mainloop()


if __name__ == "__main__":
    main()
