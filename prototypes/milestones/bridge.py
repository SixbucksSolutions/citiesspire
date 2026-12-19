"""Play a short San Francisco traffic run on an offline map."""

import argparse
import sys
import time
import tkinter as tk
from collections import Counter
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path

from corridor import BRIDGE, I280, LENGTHS, LINKS, PATHS, US101, on_road
from demo_window import Anchor, fit_demo
from inspector import draw_comparison, draw_inspector
from motion import GAP, PROFILES, STEPS, Sample, TrafficFlow
from road_metrics import TrafficStats
from rules import load_packs
from run_trace import RunTrace, vehicle_rows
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

ROADS = {
    "surface": ("Surface road", "1 vehicle per tick", (569, 328)),
    "freeway": ("Freeway", "2 vehicles per tick", (660, 323)),
    "ramp": ("I-280 connector", "Open the second approach", (555, 502)),
}


def reading_data(reading):
    """Serialize an immutable reading without copying its mapping proxy."""
    return {
        "tick": reading.tick,
        "substep": reading.substep,
        "roads": {key: asdict(value) for key, value in reading.roads.items()},
        "wait": reading.wait,
        "offmap_wait": reading.offmap_wait,
        "completed": reading.completed,
    }


BADGES = {
    "city.regional-connector": "Connect two gateways",
    "city.full-throttle": "Connect two by freeway",
    "city.crossroads": "Link all three by freeway",
}


class BridgeMap:
    trace: RunTrace | None = None
    exit_road = "bridge"
    slow = False
    panel_heading = "Bay Bridge"
    trip_labels = ("Cars across", "Trucks across")

    def __init__(
        self, root, demo=False, *, seed=42, trace_dir=None, trace_enabled=True
    ):
        self.demo = demo
        self.seed = seed
        self.trace_dir = trace_dir
        self.trace_enabled = trace_enabled
        self.root = root
        self.trace = None
        self.trace_error_reported = False
        root.title(
            "CitiesSpire  ·  Bay Bridge traffic" + ("  ·  Guided demo" if demo else "")
        )
        root.resizable(False, False)
        # Integer image sampling keeps the map within the standard library.
        fit = fit_demo(root, WIDTH, HEIGHT, margin=(36, 98), fixed=True)
        scale = next((s for s in (1, 0.875, 0.75, 0.625) if fit >= s), 0.5)
        self.scale: float = scale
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
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.names = {key: entry.name for key, entry in load_packs([STOCK]).items()}
        self.reset()
        self.frame()

    def reset(self):
        if getattr(self, "city", None) and self.city.tick == RUN_LENGTH:
            self.baseline = self.stats.current
            self.baseline_demand = self.stats.demand
            self.baseline_label = self.run_label
            self.baseline_run_id = self.trace.run_id if self.trace is not None else None
        elif not hasattr(self, "baseline"):
            self.baseline = None
            self.baseline_demand = None
            self.baseline_label = "Previous run"
            self.baseline_run_id = None
        previous = getattr(self, "trace", None)
        previous_run_id = previous.run_id if previous else None
        self.finish_trace("restart")
        self.clock = Clock(paused=True)
        self.earned = set()
        self.crossed = Counter()
        self.history = []
        self.queue_peak = 0
        self.setup_traffic()
        self.stats = TrafficStats(self.city.seed)
        self.readings = []
        self.reading = self.stats.current
        self.selected_road = None
        self.congestion = False
        self.comparing = False
        self.matched = False
        self.rate = None
        self.focus = None
        self.final_sample = False
        self.last = time.monotonic_ns()
        if getattr(self, "trace_enabled", False):
            self.trace = RunTrace(
                self.city.seed,
                self.demo,
                getattr(self, "trace_dir", None),
                getattr(self, "session_id", None),
            )
            self.session_id = self.trace.session_id
            self.trace_error_reported = False
            self.trace_event(
                "run_start",
                previous_run_id=previous_run_id,
                reason="restart" if previous_run_id else "window_open",
                units={
                    "position": "map_pixels",
                    "speed": "map_pixels_per_substep",
                    "substeps_per_tick": STEPS,
                },
                profiles={kind: asdict(profile) for kind, profile in PROFILES.items()},
                road_lengths=LENGTHS,
                road_measurements={
                    "ownership": "road containing vehicle front",
                    "speed_window_substeps": 5 * STEPS,
                    "wait_units": "stopped vehicle-ticks",
                    "offmap_wait": "separate from road wait; included in network wait",
                    "completed": f"trips observed on road and finished at {self.exit_road} exit",
                },
                minimum_gap=GAP,
                run_length=RUN_LENGTH,
                built=sorted(self.built),
                awards=[],
                displayed=self.displayed_summary(),
            )
            if not self.trace.error and getattr(self, "root", None):
                self.root.title(self.window_title())
        self.draw()

    def window_title(self) -> str:
        return "CitiesSpire  ·  Bay Bridge traffic" + (
            "  ·  Guided demo" if self.demo else ""
        )

    def setup_traffic(self):
        self.city = City(getattr(self, "seed", 42), interactive=True)
        self.built = set()
        self.sample = Sample({}, 0, ())
        self.flow = TrafficFlow()
        self.run_label = "No connection"

    def trace_status(self):
        trace = self.trace
        if trace and trace.error and not self.trace_error_reported:
            self.trace_error_reported = True
            if sys.stderr is not None:
                try:
                    print(
                        f"CitiesSpire: run trace unavailable ({trace.error}).",
                        file=sys.stderr,
                    )
                except OSError:
                    pass
            if getattr(self, "root", None):
                self.root.title("CitiesSpire · Bay Bridge traffic · Trace unavailable")

    def trace_event(self, event, **payload):
        trace = self.trace
        if trace and not trace.closed:
            trace.emit(event, self.city.tick, **payload)
        self.trace_status()

    def finish_trace(self, reason):
        trace = self.trace
        if trace and not trace.closed:
            trace.finish(
                reason,
                self.city.tick,
                built=sorted(self.built),
                awards=sorted(self.earned),
                displayed=self.displayed_summary(include_vehicles=True),
                comparison=self.comparison_data(),
            )
        self.trace_status()

    def close(self):
        self.finish_trace("window_close")
        self.root.destroy()

    def displayed_summary(self, include_vehicles=False):
        """Exactly the committed sample and counters currently shown in the panel."""
        index = self.clock.progress_ns * STEPS // SECOND_NS
        if self.city.tick == RUN_LENGTH or self.final_sample:
            index = STEPS
        counts = self.crossed + Counter(t.kind for t in self.sample.departures)
        summary = {
            "sample_substep": index if self.flow.frames else None,
            "crossed_by_kind": {kind: counts[kind] for kind in PROFILES},
            "queued": self.sample.queued,
            "offmap": self.sample.outside,
            "onmap": len(self.sample.bodies),
            "peak_queue": max(self.history + [self.queue_peak]),
            "current_tick_peak": self.queue_peak,
            "speed": self.clock.speed,
            "paused": self.clock.paused,
            "actual_rate": self.rate,
            "road_stats": reading_data(self.reading),
            "selected_road": self.selected_road,
            "congestion": self.congestion,
        }
        if include_vehicles:
            progress = self.clock.progress_ns * STEPS / SECOND_NS
            fraction = 0 if index == STEPS else progress - int(progress)
            trips = self.city.waiting + (
                self.flow.frames[-1].departures if self.flow.frames else ()
            )
            following = (
                self.flow.frames[min(STEPS, index + 1)] if self.flow.frames else None
            )
            previous = (
                self.flow.frames[index - 1] if self.flow.frames and index else None
            )
            summary["render_fraction"] = fraction
            summary["vehicles"] = vehicle_rows(
                self.sample,
                trips,
                previous=previous,
                following=following,
                fraction=fraction,
            )
        return summary

    def trace_tick(self, event):
        trace = self.trace
        if trace is None or trace.closed or trace.error:
            return
        end = (
            self.flow.frames[-1]
            if self.flow.frames
            else Sample({}, len(self.city.waiting), ())
        )
        prior = self.flow.frames[-2] if len(self.flow.frames) > 1 else end
        vehicles = vehicle_rows(end, self.city.waiting, previous=prior)
        exits = []
        for trip in event["crossings"]:
            # The final live body before departure determines its exit speed.
            exit_road, before_exit = next(
                sample.bodies[trip["id"]]
                for sample in reversed(self.flow.frames)
                if trip["id"] in sample.bodies
            )
            front = LENGTHS[exit_road]
            rear = front - PROFILES[trip["kind"]].length
            lateral = getattr(before_exit, "lateral", None)
            exits.append(
                dict(
                    trip,
                    status="exited",
                    road=exit_road,
                    front=front,
                    rear=rear,
                    speed=front - before_exit.front,
                    entering_from=before_exit.entering_from,
                    front_xy=on_road(exit_road, front, None, lateral),
                    rear_xy=on_road(exit_road, rear, None, lateral),
                )
            )
            if lateral is not None:
                exits[-1].update(
                    lane=getattr(before_exit, "lane", None), lateral=lateral
                )
        by_id = {row["id"]: row for row in vehicles + exits}
        crossed = self.crossed + Counter(t.kind for t in end.departures)
        self.trace_event(
            "tick_snapshot",
            sample_substep=STEPS,
            built=sorted(self.built),
            route=self.city.route,
            ramp=self.city.ramp,
            roads=self.city.roads.links,
            speed=self.clock.speed,
            paused=self.clock.paused,
            arrivals=[
                {key: by_id[identity][key] for key in ("id", "slot", "kind", "origin")}
                for identity in event["arrivals"]
            ],
            exits=exits,
            vehicles=vehicles,
            awards=sorted(self.earned),
            new_awards=event["awards"],
            counters={
                "waiting": len(vehicles),
                "onmap": len(end.bodies),
                "offmap": end.outside,
                "queued": end.queued,
                "current_tick_peak": max(s.queued for s in self.flow.frames),
                "peak_queue": max(
                    self.history + [max(s.queued for s in self.flow.frames)]
                ),
                "crossed_by_kind": {kind: crossed[kind] for kind in PROFILES},
                "waiting_by_kind": {
                    kind: sum(v["kind"] == kind for v in vehicles) for kind in PROFILES
                },
            },
            road_stats=reading_data(self.stats.current),
            displayed=self.displayed_summary(),
        )

    def comparison_data(self):
        return {
            "window": [1, RUN_LENGTH],
            "complete": self.city.tick == RUN_LENGTH,
            "baseline": reading_data(self.baseline) if self.baseline else None,
            "current": reading_data(self.stats.current),
            "matched": self.matched,
            "baseline_label": self.baseline_label,
            "run_label": self.run_label,
            "baseline_run_id": self.baseline_run_id,
            "current_run_id": self.trace.run_id if self.trace else None,
        }

    def px(self, n):
        return round(n * self.scale)

    def label(
        self,
        x,
        y,
        text,
        size=15,
        color=INK,
        weight="normal",
        anchor: Anchor = "w",
    ):
        self.view.create_text(
            self.px(x),
            self.px(y),
            text=text,
            fill=color,
            anchor=anchor,
            font=("Segoe UI", -self.px(size), weight),
            tags=("ui", "overlay") if getattr(self, "drawing_overlay", False) else "ui",
        )

    def box(self, x, y, w, h, fill, outline=""):
        self.view.create_rectangle(
            self.px(x),
            self.px(y),
            self.px(x + w),
            self.px(y + h),
            fill=fill,
            outline=outline,
            tags=("ui", "overlay") if getattr(self, "drawing_overlay", False) else "ui",
        )

    def hit(self, x, y, w, h, action):
        self.actions.append((x, y, x + w, y + h, action))

    def target(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        action = next(
            (
                a
                for left, top, right, bottom, a in reversed(self.actions)
                if left <= x <= right and top <= y <= bottom
            ),
            None,
        )
        if action is not None:
            return action
        if x >= 972 or y < HEADER:
            return None
        # Logical pixels keep the selection tolerance identical at every UI scale.
        nearest = (float("inf"), None)
        for key, path in self.visible_roads().items():
            for a, b in pairwise(path):
                dx, dy = b[0] - a[0], b[1] - a[1]
                ratio = max(
                    0,
                    min(
                        1,
                        ((x - a[0]) * dx + (y - HEADER - a[1]) * dy)
                        / (dx * dx + dy * dy),
                    ),
                )
                distance = (
                    (x - a[0] - ratio * dx) ** 2 + (y - HEADER - a[1] - ratio * dy) ** 2
                ) ** 0.5
                if distance < nearest[0]:
                    nearest = (distance, key)
        return f"inspect:{nearest[1]}" if nearest[0] <= 12 else None

    def visible_roads(self):
        roads = {"us101": US101, "i280": I280, "bridge": BRIDGE}
        roads.update(
            {key: LINKS[key] for key in ("surface", "freeway") if key in self.built}
        )
        if "ramp" in self.built:
            roads["i280"] = PATHS["i280"]
        return roads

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
        if action == "overlay":
            return
        if action and (
            action.startswith("inspect:")
            or action in ("congestion", "comparison", "close_inspector")
        ):
            if action.startswith("inspect:"):
                self.selected_road = action.split(":", 1)[1]
                self.comparing = False
            elif action == "congestion":
                self.congestion = not self.congestion
            elif action == "comparison":
                self.comparing = True
                self.selected_road = None
            else:
                self.selected_road = None
                self.comparing = False
            self.trace_event(
                "action",
                action=action,
                control=action,
                displayed=self.displayed_summary(include_vehicles=True),
            )
            self.draw()
            return
        if action == "restart":
            self.trace_event(
                "action",
                action=action,
                control="restart",
                displayed=self.displayed_summary(include_vehicles=True),
            )
            self.reset()
            return
        if self.city.tick >= RUN_LENGTH:
            return
        if action in ROADS:
            if not self.city.build(action):
                return
            if not self.built and not self.demo:
                self.clock.paused = False
                self.last = time.monotonic_ns()
            self.built.add(action)
            if action in ("surface", "freeway"):
                self.run_label = (
                    "Surface only"
                    if action == "surface"
                    else "Freeway at start"
                    if self.city.tick == 0
                    else f"Freeway at tick {self.city.tick}"
                )
            control = f"build_{action}"
        elif action in SPEEDS or (action == " " and self.built):
            self.clock.control(action)
            self.rate = None
            self.last = time.monotonic_ns()
            if action == " ":
                control = "pause" if self.clock.paused else "resume"
            else:
                control = f"speed_{self.clock.speed}x"
        else:
            return
        self.trace_event(
            "action",
            action=action,
            control=control,
            built=sorted(self.built),
            displayed=self.displayed_summary(include_vehicles=True),
        )
        self.draw()

    def road(self, path, width, color, dashed=False):
        coords = [(self.px(x), self.px(y + HEADER)) for x, y in path]
        self.view.create_line(
            coords,
            fill=color,
            width=self.px(width),
            capstyle="round",
            joinstyle="round",
            dash=(7, 7) if dashed else (),
            tags="ui",
        )

    def draw_map(self, available):
        visible = self.visible_roads()
        roads = list(visible.values())
        for key, path in visible.items():
            if key == self.selected_road or self.focus == f"inspect:{key}":
                self.road(path, 24, GOLD if key == self.selected_road else MINT)
        for width, color in ((17, PAPER), (14, INK), (9, "#355565")):
            for path in roads:
                self.road(path, width, color)
        for path in roads:
            self.road(path, 1, "#eaf3f0", True)
        if self.congestion:
            for key, path in visible.items():
                row = self.reading.roads[key]
                ratio = row.stopped / row.onmap if row.onmap else 0
                color = "#ce493b" if ratio >= 0.5 else GOLD if ratio else TEAL
                self.road(path, 5, color)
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
            active = SPEEDS.get(key) == self.clock.speed and not self.slow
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
        self.label(x, 105, self.panel_heading, 30, INK, "bold")
        self.label(x, 145, "Eastbound traffic", 16, MUTED)
        if self.sample.outside:
            self.label(
                1284, 145, f"{self.sample.outside} off map", 14, MUTED, anchor="e"
            )
        counts = self.crossed + Counter(t.kind for t in self.sample.departures)
        for i, (name, value) in enumerate(
            [
                (self.trip_labels[0], counts["car"]),
                (self.trip_labels[1], counts["truck"]),
                ("Queued", self.sample.queued),
            ]
        ):
            left = x + i * 105
            self.label(left, 193, str(value), 29, TEAL if i < 2 else INK, "bold")
            self.label(left, 223, name, 14, MUTED)
        self.label(x, 264, "Peak queue per tick", 14, INK, "bold")
        history = self.history + [self.queue_peak]
        peak = max(history)
        self.label(1284, 264, f"Peak {peak}", 14, MUTED, anchor="e")
        for i, n in enumerate(history):
            height = 58 * n / max(peak, 1)
            self.box(x + i * 5, 342 - height, 4, height, "#e78d3b")
        self.box(x, 342, 300, 1, LINE)
        self.draw_tools(available)

    def draw_tools(self, available):
        x = 988
        self.label(
            x, 383, "Guided demo" if self.demo else "Road works", 20, INK, "bold"
        )
        if self.demo:
            prompt = self.demo_prompt()
        elif self.city.tick == RUN_LENGTH:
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

    def demo_prompt(self):
        if self.city.tick == RUN_LENGTH:
            return "Tick 60 complete.\nRestart to try the other route."
        if not self.built:
            return "Choose Surface road or Freeway.\nThen add I-280 before starting."
        if self.city.tick == 0 and self.clock.paused:
            if not self.city.ramp:
                return "Add I-280 before starting.\nPress Space to start."
            return "Both approaches connected.\nPress Space to start."
        if self.final_sample and self.city.tick == 40 and self.clock.paused:
            if self.city.route == "surface":
                return "Inspect tick 40 queue and counters.\nResume as-is or build Freeway."
            return "Freeway built. Still paused.\nPress Space / Resume to continue."
        if self.city.tick < 40 and self.city.route == "surface" and self.city.ramp:
            return "At tick 40, inspect the queue.\nThen try adding the freeway."
        return "Watch traffic through tick 60.\nSpace pauses. 1 / 2 / 3 set speed."

    def draw(self):
        self.drawing_overlay = False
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
        self.view.configure(
            cursor="hand2" if self.focus and self.focus != "overlay" else ""
        )
        self.vehicles()
        self.drawing_overlay = True
        self.draw_inspection_controls()
        if self.comparing:
            self.hit(25, 130, 344, 474, "overlay")
            draw_comparison(self)
        elif self.selected_road:
            self.hit(25, 130, 344, 474, "overlay")
            draw_inspector(self)
        self.drawing_overlay = False

    def draw_inspection_controls(self):
        for x, name, action in (
            (100, "Congestion: " + ("on" if self.congestion else "off"), "congestion"),
            (290, "Compare runs", "comparison"),
        ):
            self.box(x, 88, 180, 34, PAPER, LINE)
            self.label(x + 12, 105, name, 14, INK, "bold")
            self.hit(x, 88, 180, 34, action)
        if self.comparing or self.selected_road:
            return
        self.box(100, 130, 275, 67 if self.congestion else 32, PAPER)
        self.hit(100, 130, 275, 67 if self.congestion else 32, "overlay")
        self.label(112, 146, "Click a solid road to inspect traffic", 13, MUTED)
        if self.congestion:
            self.label(112, 169, "Stopped / vehicles on road", 12, MUTED)
            for x, color, text in (
                (112, TEAL, "No stops"),
                (205, GOLD, "<50%"),
                (286, "#ce493b", "≥50%"),
            ):
                self.box(x, 185, 12, 5, color)
                self.label(x + 17, 187, text, 11)

    def vehicles(self):
        self.view.delete("traffic")
        if not self.flow.frames:
            return
        # Interpolate only between consecutive committed motion samples.
        progress = self.clock.progress_ns * STEPS / SECOND_NS
        if self.city.tick == RUN_LENGTH or self.final_sample:
            progress = STEPS
        index = int(progress)
        fraction = progress - index
        following = self.flow.frames[min(STEPS, index + 1)].bodies
        for vehicle_id, (road, body) in self.sample.bodies.items():
            after = following.get(vehicle_id)
            shift = after[1].speed * fraction if after else 0
            a = on_road(road, body.rear + shift, body.entering_from)
            b = on_road(road, body.front + shift, body.entering_from)
            color = GOLD if body.trip.kind == "truck" else PAPER
            for width, fill in [(8, INK), (5, color)]:
                self.view.create_line(
                    self.px(a[0]),
                    self.px(a[1] + HEADER),
                    self.px(b[0]),
                    self.px(b[1] + HEADER),
                    width=self.px(width),
                    fill=fill,
                    capstyle="butt",
                    tags="traffic",
                )
            if not body.speed:
                self.view.create_oval(
                    self.px(a[0] - 2),
                    self.px(a[1] + HEADER - 2),
                    self.px(a[0] + 2),
                    self.px(a[1] + HEADER + 2),
                    fill="#fa553a",
                    outline="",
                    tags="traffic",
                )
        if hasattr(self.view, "tag_raise"):
            self.view.tag_raise("overlay")

    def on_tick(self) -> str | None:
        """Record any scenario measurements and return a guided pause reason."""
        if (
            self.demo
            and self.city.tick == 40
            and self.city.route == "surface"
            and self.city.ramp
        ):
            return "guided_tick_40"
        return None

    def step(self):
        self.final_sample = False
        if self.flow.frames:
            previous = self.flow.frames[-1]
            # Include fixed substeps skipped by the display's playback rate.
            self.history.append(max(sample.queued for sample in self.flow.frames))
            self.crossed.update(t.kind for t in previous.departures)
        event = self.city.step(lambda work, items: work(items), flow=self.flow)
        self.readings = self.stats.record(
            self.city.tick, self.flow.frames, event["arrivals"]
        )
        self.earned.update(event["awards"])
        hold = self.on_tick()
        if hold:
            self.final_sample = True
            self.clock.paused = True
            self.clock.progress_ns = 0
            self.clock.completions.clear()
            self.rate = None
        if self.city.tick == RUN_LENGTH:
            self.clock.paused = True
            self.matched = (
                self.baseline is not None and self.baseline_demand == self.stats.demand
            )
            self.comparing = self.baseline is not None
            if self.comparing:
                self.selected_road = None
        self.show_sample()
        self.trace_tick(event)
        if self.final_sample or self.city.tick == RUN_LENGTH:
            self.trace_event(
                "auto_pause",
                reason=hold or "complete",
                displayed=self.displayed_summary(include_vehicles=True),
            )
        if self.city.tick == RUN_LENGTH:
            self.finish_trace("complete")

    def show_sample(self):
        index = self.clock.progress_ns * STEPS // SECOND_NS
        if self.city.tick == RUN_LENGTH or self.final_sample:
            index = STEPS
        self.queue_peak = max(sample.queued for sample in self.flow.frames[: index + 1])
        current = self.flow.frames[index]
        self.reading = self.readings[index]
        if current is not self.sample:
            self.sample = current
            self.draw()
        else:
            self.vehicles()

    def frame(self):
        now = time.monotonic_ns()
        if self.clock.due((now - self.last) // (4 if self.slow else 1)):
            self.rate = self.clock.completed(now)
            self.step()
        elif not self.clock.paused and self.flow.frames:
            self.show_sample()
        self.last = now
        self.view.after(30 if not self.clock.paused else 80, self.frame)


def launch(map_type=BridgeMap, *, guided=False):
    parser = argparse.ArgumentParser(description=map_type.__doc__ or __doc__)
    parser.add_argument(
        "--demo", action="store_true", default=guided, help="Guide a 60-tick road demo"
    )
    parser.add_argument(
        "--seed", type=int, default=42, help="Deterministic scenario seed"
    )
    parser.add_argument(
        "--trace-dir", type=Path, help="Override the local run trace directory"
    )
    args = parser.parse_args()
    window = tk.Tk()
    app = map_type(window, demo=args.demo, seed=args.seed, trace_dir=args.trace_dir)
    from playtest_watch import start_for_window

    stop = start_for_window(app.trace, window=app)
    try:
        window.mainloop()
    finally:
        stop.set()


if __name__ == "__main__":
    launch()
