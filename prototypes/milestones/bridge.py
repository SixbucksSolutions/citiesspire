"""Play a short San Francisco traffic run on an offline map."""

import math
import time
import tkinter as tk
from collections import Counter
from itertools import pairwise
from pathlib import Path

from rules import load_packs
from traffic import RUN_LENGTH, SECOND_NS, SPEEDS, STOCK, City, Clock

INK = "#102f39"
NAVY = "#102732"
PAPER = "#fcfbf6"
TEAL = "#007a70"
MINT = "#84e4c0"
GOLD = "#ffbd4a"
MUTED = "#51696e"
LINE = "#d5dfda"
WIDTH, HEIGHT = 1312, 832
HEADER = 64

# Map pixels, measured from the upper left. The colored routes are schematic.
JUNCTION = (609, 443)
LANDING = (700, 223)
US101 = [
    (678, 768),
    (682, 708),
    (699, 659),
    (681, 616),
    (673, 560),
    (650, 511),
    (637, 477),
    JUNCTION,
]
I280 = [(443, 768), (441, 716), (429, 644), (446, 594), (483, 566), (510, 531)]
BRIDGE = [
    LANDING,
    (739, 176),
    (778, 109),
    (796, 90),
    (806, 76),
    (849, 79),
    (914, 95),
    (960, 95),
]
LINKS = {
    "surface": [
        JUNCTION,
        (585, 418),
        (585, 361),
        (569, 344),
        (569, 315),
        (607, 277),
        (650, 277),
        LANDING,
    ],
    "freeway": [JUNCTION, (621, 391), (643, 348), (661, 322), (672, 261), LANDING],
    "ramp": [I280[-1], (535, 510), (581, 491), JUNCTION],
}
ROADS = {
    "surface": ("Surface road", "1 vehicle per tick", (569, 328)),
    "freeway": ("Freeway", "2 vehicles per tick", (660, 323)),
    "ramp": ("I-280 connector", "Open the second approach", (555, 502)),
}
BADGES = {
    "city.regional-connector": "Connect two gateways",
    "city.full-throttle": "Connect two by freeway",
    "city.crossroads": "Link all three by freeway",
}


def position(path, progress):
    """Interpolate a crossing along the path by distance."""
    distance = progress * sum(math.dist(a, b) for a, b in pairwise(path))
    for a, b in pairwise(path):
        length = math.dist(a, b)
        if distance <= length:
            ratio = distance / length
            return (a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio)
        distance -= length
    return path[-1]


class BridgeMap:
    def __init__(self, root):
        root.title("CitiesSpire  ·  Bay Bridge")
        root.resizable(False, False)
        # Use integer image sampling so Python 3.11+ needs only the standard library.
        fit = min(
            (root.winfo_screenwidth() - 36) / WIDTH,
            (root.winfo_screenheight() - 98) / HEIGHT,
        )
        scale = next((s for s in (1, 0.875, 0.75, 0.625) if fit >= s), 0.5)
        self.scale = scale
        self.view = tk.Canvas(
            root,
            width=self.px(WIDTH),
            height=self.px(HEIGHT),
            highlightthickness=0,
            bg=PAPER,
        )
        self.view.pack()
        terrain = tk.PhotoImage(file=str(Path(__file__).with_name("peninsula.png")))
        if scale < 1:
            num, den = scale.as_integer_ratio()
            terrain = terrain.zoom(num).subsample(den)
        self.terrain = terrain
        self.view.create_image(0, self.px(HEADER), anchor="nw", image=terrain)
        self.view.bind("<Motion>", self.motion)
        self.view.bind("<Leave>", lambda event: self.hover(None))
        self.view.bind("<Button-1>", self.click)
        root.bind("<KeyPress>", lambda event: self.act(event.char))
        self.names = {key: entry.name for key, entry in load_packs([STOCK]).items()}
        self.reset()
        self.frame()

    def reset(self):
        self.city = City(42, interactive=True)
        self.clock = Clock(paused=True)
        self.built = set()
        self.earned = set()
        self.crossed = Counter()
        self.history = []
        self.trips = []
        self.rate = None
        self.focus = None
        self.last = time.monotonic_ns()
        self.draw()

    def px(self, n):
        return round(n * self.scale)

    def label(self, x, y, text, size=15, color=INK, weight="normal", anchor="w"):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=text,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), weight),
            tags="ui",
        )

    def box(self, x, y, w, h, fill, outline=""):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline=outline,
            tags="ui",
        )

    def hit(self, x, y, w, h, action):
        self.actions.append((x, y, x + w, y + h, action))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        return next(
            (a for l, t, r, b, a in self.actions if l <= x <= r and t <= y <= b), None
        )

    def hover(self, action):
        if self.focus != action:
            self.focus = action
            self.draw()

    def motion(self, event):
        self.hover(self.target(event))

    def click(self, event):
        self.act(self.target(event))
        self.hover(self.target(event))

    def act(self, action):
        if action == "restart":
            self.reset()
            return
        if self.city.tick >= RUN_LENGTH:
            return
        if action in ROADS:
            if not self.city.build(action):
                return
            if not self.built:
                self.clock.paused = False
                self.last = time.monotonic_ns()
            self.built.add(action)
        elif action in SPEEDS or (action == " " and self.built):
            self.clock.control(action)
            self.rate = None
            self.last = time.monotonic_ns()
        else:
            return
        self.draw()

    def road(self, path, width, color, dashed=False):
        coords = [(self.px(x), self.px(y + HEADER)) for x, y in path]
        self.view.create_line(
            coords,
            fill=color,
            width=self.px(width),
            capstyle="round",
            joinstyle="round",
            dash=(7, 7) if dashed else None,
            tags="ui",
        )

    def draw_map(self, available):
        roads = [US101, I280, BRIDGE] + [p for k, p in LINKS.items() if k in self.built]
        for width, color in ((17, PAPER), (14, INK), (9, "#355565")):
            for path in roads:
                self.road(path, width, color)
        for path in roads:
            self.road(path, 1, "#eaf3f0", True)
        for key in available:
            color = TEAL if key == self.focus else INK
            self.road(LINKS[key], 9, PAPER)
            self.road(LINKS[key], 5, color, True)
            x, y = ROADS[key][2]
            y += HEADER
            self.view.create_oval(
                self.px(x - 17),
                self.px(y - 17),
                self.px(x + 17),
                self.px(y + 17),
                fill=GOLD if key != self.focus else MINT,
                outline=INK,
                width=2,
                tags="ui",
            )
            self.label(x, y - 2, "+", 26, INK, "bold", "center")
            self.hit(x - 21, y - 21, 42, 42, key)
        for x, y, name, w in [
            (714, 696, "US-101", 82),
            (275, 644, "I-280", 74),
            (814, 137, "Bay Bridge", 112),
        ]:
            self.box(x, y + HEADER, w, 32, NAVY)
            self.label(x + w / 2, y + HEADER + 15, name, 15, PAPER, "bold", "center")
        self.label(58, HEADER + 52, "N", 15, PAPER, "bold", "center")
        self.view.create_polygon(
            *map(
                self.px,
                (58, HEADER + 68, 49, HEADER + 94, 58, HEADER + 89, 67, HEADER + 94),
            ),
            fill=PAPER,
            tags="ui",
        )
        self.box(32, HEIGHT - 40, 100, 4, PAPER)
        self.label(82, HEIGHT - 58, "2 km", 14, PAPER, "bold", "center")

    def draw_header(self):
        self.box(0, 0, WIDTH, HEADER, NAVY)
        for x, h in ((24, 17), (34, 32), (44, 24)):
            self.box(x, 47 - h, 7, h, MINT)
        self.label(65, 30, "CitiesSpire", 24, PAPER, "bold")
        self.label(225, 32, "San Francisco", 17, "#bdd1d3")
        done = self.city.tick >= RUN_LENGTH
        state = "Complete" if done else "Paused" if self.clock.paused else "Running"
        self.label(468, 31, state, 15, GOLD if self.clock.paused else MINT, "bold")
        self.label(560, 31, f"Tick {self.city.tick} / {RUN_LENGTH}", 15, PAPER)
        if self.rate is not None and not self.clock.paused:
            self.label(700, 31, f"Actual {self.rate:.1f}×", 15, "#bdd1d3")
        self.box(0, HEADER - 3, WIDTH * self.city.tick / RUN_LENGTH, 3, MINT)
        controls = [(" ", "Resume" if self.clock.paused else "Pause", 866, 104)]
        controls.extend(
            (key, f"{speed}×", 980 + i * 58, 52)
            for i, (key, speed) in enumerate(SPEEDS.items())
        )
        controls.append(("restart", "Restart", 1180, 108))
        for key, name, x, w in controls:
            enabled = key == "restart" or (not done and (key != " " or self.built))
            active = SPEEDS.get(key) == self.clock.speed
            fill = MINT if active else "#385762" if self.focus == key else "#203e4a"
            self.box(x, 13, w, 37, fill)
            self.label(
                x + w / 2,
                31,
                name,
                15,
                INK if active else PAPER if enabled else "#81989d",
                "bold",
                "center",
            )
            if enabled:
                self.hit(x, 13, w, 37, key)

    def draw_panel(self, available):
        x = 988
        self.label(x, 105, "Bay Bridge", 30, INK, "bold")
        self.label(x, 145, "Eastbound traffic", 16, MUTED)
        for i, (name, value) in enumerate(
            [
                ("Cars", self.crossed["car"]),
                ("Trucks", self.crossed["truck"]),
                ("Waiting", len(self.city.waiting)),
            ]
        ):
            left = x + i * 105
            self.label(left, 193, str(value), 29, TEAL if i < 2 else INK, "bold")
            self.label(left, 223, name, 14, MUTED)
        self.label(x, 264, "Queue over time", 14, INK, "bold")
        peak = max(self.history, default=0)
        self.label(1284, 264, f"Peak {peak}", 14, MUTED, anchor="e")
        for i, n in enumerate(self.history):
            height = 58 * n / max(peak, 1)
            self.box(x + i * 5, 342 - height, 4, height, "#e78d3b")
        self.box(x, 342, 300, 1, LINE)
        self.label(x, 383, "Road works", 20, INK, "bold")
        if self.city.tick == RUN_LENGTH:
            prompt = "Run complete. Restart to try another route."
        elif not self.built:
            prompt = "Build a link from US-101 to start."
        elif not self.city.ramp:
            prompt = "Connect I-280 to invite more traffic."
        elif self.city.route == "surface":
            prompt = "Add a freeway to increase capacity."
        else:
            prompt = "Both approaches are open."
        self.label(x, 414, prompt, 14, MUTED)
        for i, (key, (name, description, _)) in enumerate(ROADS.items()):
            y = 439 + 64 * i
            active = key in available
            if active:
                self.hit(x, y, 298, 56, key)
            fill = "#e6f1eb" if active else "#f1f2eb"
            if active and key == self.focus:
                fill = GOLD
            self.box(x, y, 298, 56, fill, TEAL if active else LINE)
            self.label(
                x + 14,
                y + 17,
                name,
                16,
                INK if active or key in self.built else MUTED,
                "bold",
            )
            self.label(x + 14, y + 39, description, 13, MUTED)
            status = "Built" if key in self.built else "+ Build" if active else "—"
            self.label(
                x + 284,
                y + 27,
                status,
                15,
                TEAL if key != self.focus else INK,
                "bold",
                "e",
            )
        self.label(x, 660, "Milestones", 20, INK, "bold")
        self.label(
            1284, 660, f"{len(self.earned)} / {len(BADGES)}", 15, MUTED, anchor="e"
        )
        for i, (key, detail) in enumerate(BADGES.items()):
            y = 698 + i * 44
            earned = key in self.earned
            self.label(
                x, y + 5, "✓" if earned else "○", 20, TEAL if earned else MUTED, "bold"
            )
            self.label(x + 30, y, self.names[key], 15, TEAL if earned else INK, "bold")
            self.label(x + 30, y + 18, detail, 13, MUTED)

    def draw(self):
        self.view.delete("ui")
        self.actions = []
        available = []
        if self.city.tick < RUN_LENGTH:
            if self.city.route == "none":
                available.append("surface")
            if self.city.route != "freeway":
                available.append("freeway")
            if self.built and not self.city.ramp:
                available.append("ramp")
        self.draw_map(available)
        self.draw_header()
        self.draw_panel(available)
        self.view.configure(cursor="hand2" if self.focus else "")
        self.vehicles()

    def vehicles(self):
        self.view.delete("traffic")
        now = self.city.tick + self.clock.progress_ns / SECOND_NS
        self.trips = [trip for trip in self.trips if now - trip[0] < 5]
        for start, path, kind in self.trips:
            if now < start:
                continue
            along = (now - start) / 5
            a, b = (
                position(path, along),
                position(path, min(1, along + (0.023 if kind == "truck" else 0.012))),
            )
            for width, fill in [(8, INK), (5, GOLD if kind == "truck" else "#fffefd")]:
                self.view.create_line(
                    self.px(a[0]),
                    self.px(a[1] + HEADER),
                    self.px(b[0]),
                    self.px(b[1] + HEADER),
                    width=self.px(width),
                    fill=fill,
                    capstyle="round",
                    tags="traffic",
                )

    def step(self):
        event = self.city.step(lambda work, items: work(items))
        self.history.append(len(self.city.waiting))
        self.earned.update(event["awards"])
        for i, trip in enumerate(event["crossings"]):
            path = US101 if trip["origin"] == "us101" else I280 + LINKS["ramp"][1:]
            self.trips.append(
                (
                    self.city.tick + i * 0.45,
                    path + LINKS[self.city.route][1:] + BRIDGE[1:],
                    trip["kind"],
                )
            )
            self.crossed[trip["kind"]] += 1
        if self.city.tick == RUN_LENGTH:
            self.clock.paused = True
        self.draw()

    def frame(self):
        now = time.monotonic_ns()
        if self.clock.due(now - self.last):
            self.rate = self.clock.completed(now)
            self.step()
        elif not self.clock.paused:
            self.vehicles()
        self.last = now
        self.view.after(30 if not self.clock.paused else 80, self.frame)


if __name__ == "__main__":
    window = tk.Tk()
    BridgeMap(window)
    window.mainloop()
