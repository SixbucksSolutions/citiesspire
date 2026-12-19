"""Play a two-lane closure on the eastbound approach to the Bay Bridge."""

import time
from typing import cast

from bridge import HEADER, INK, LINE, PAPER, BridgeMap, launch
from corridor import LINKS
from incident import BLOCK_END, BLOCK_START, IncidentFlow, LaneBody, make_city
from incident_panel import draw_controls, draw_corridor, draw_results, draw_traffic
from incident_view import draw_lanes
from inspector import draw_comparison, draw_inspector
from motion import STEPS
from traffic import RUN_LENGTH, SPEEDS


class IncidentMap(BridgeMap):
    """Block and reopen the right lane, then compare a replay without work."""

    exit_road = "freeway"
    panel_heading = "Bridge entry"
    trip_labels = ("Cars in", "Trucks in")
    baseline_extra = None

    def window_title(self):
        return "CitiesSpire  ·  Bay Bridge  ·  Blocked lane"

    def reset(self):
        if getattr(self, "city", None) and self.city.tick == RUN_LENGTH:
            self.baseline_extra = self.results()
        super().reset()

    def setup_traffic(self):
        self.city = make_city(self.seed)
        self.flow = IncidentFlow()
        self.sample = self.flow.initial_sample()
        self.built = {"freeway"}
        self.run_label = "Open"
        self.slow = False
        self.tracked_id = None
        self.at_36 = None
        self.blocked_steps = 0

    @property
    def ever_blocked(self):
        return self.blocked_steps > 0

    def on_tick(self):
        # Every committed substep counts even if playback skipped rendering it.
        self.blocked_steps += sum(f.blocked for f in self.flow.frames[1:])
        if self.ever_blocked:
            self.run_label = "Closure"
        if self.city.tick == 12 and not self.flow.requested and not self.ever_blocked:
            return "incident_place"
        if self.city.tick == 36:
            self.at_36 = self.stats.current.completed
            if self.flow.requested:
                return "incident_clear"
        return None

    def results(self):
        return {
            "at_36": self.at_36,
            "completed": self.stats.current.completed,
            "peak": max(self.history + [self.queue_peak]),
            "wait": self.stats.current.wait,
            "merges": self.sample.merges,
            "blocked_ticks": self.blocked_steps / STEPS,
        }

    def comparison_data(self):
        data = super().comparison_data()
        if data["complete"]:
            data.update(
                incident_baseline=self.baseline_extra, incident_current=self.results()
            )
        return data

    def incident_state(self, sample):
        return {
            "requested": self.flow.requested,
            "blocked": sample.blocked,
            "merges": sample.merges,
        }

    def displayed_summary(self, include_vehicles=False):
        return dict(
            super().displayed_summary(include_vehicles),
            incident=self.incident_state(self.sample),
            tracked_id=self.tracked_id,
            playback_rate=0.25 if self.slow else self.clock.speed,
        )

    def trace_event(self, event, **payload):
        if event == "run_start":
            payload.update(
                scenario="blocked_lane",
                work_zone=[BLOCK_START, BLOCK_END],
                exit_road=self.exit_road,
            )
        elif event == "tick_snapshot":
            payload["incident"] = self.incident_state(self.flow.frames[-1])
            payload["lane_steps"] = [
                dict(
                    self.incident_state(frame),
                    substep=i,
                    positions=[
                        (ident, b.front, cast(LaneBody, b).lateral)
                        for ident, (_, b) in frame.bodies.items()
                    ],
                )
                for i, frame in enumerate(self.flow.frames[1:], 1)
            ]
        super().trace_event(event, **payload)

    def act(self, action):
        if action in ("surface", "ramp", "freeway", "congestion"):
            return
        if action in ("slow", "toggle_lane"):
            if self.city.tick == RUN_LENGTH:
                return
            if action == "slow":
                self.slow = not self.slow
                self.clock.control("1")
                self.rate = None
                self.last = time.monotonic_ns()
                control = "slow_motion" if self.slow else "speed_1x"
            else:
                self.flow.set_blocked(not self.flow.requested)
                control = "block_right" if self.flow.requested else "clear_right"
            self.trace_event(
                "action",
                action=action,
                control=control,
                displayed=self.displayed_summary(True),
            )
            self.draw()
            return
        if action in SPEEDS and self.city.tick < RUN_LENGTH:
            self.slow = False
        super().act(action)

    def visible_roads(self):
        return {"freeway": LINKS["freeway"]}

    def draw(self):
        self.drawing_overlay = False
        self.view.delete("ui")
        self.actions = []
        if self.tracked_id not in self.sample.bodies:
            trucks = [
                b for _, b in self.sample.bodies.values() if b.trip.kind == "truck"
            ]
            pick = min(
                trucks,
                key=lambda b: (-cast(LaneBody, b).lateral, b.trip.slot),
                default=None,
            )
            self.tracked_id = pick.trip.id if pick else None
        draw_corridor(self)
        self.draw_header()
        self.draw_panel([])
        self.drawing_overlay = True
        for x, title, control in (
            (100, "Inspect freeway", "inspect:freeway"),
            (290, "Compare runs", "comparison"),
        ):
            self.box(x, 88, 180, 34, PAPER, LINE)
            self.label(x + 12, 105, title, 14, INK, "bold")
            self.hit(x, 88, 180, 34, control)
        if self.comparing and self.matched:
            draw_results(self)
        elif self.comparing or self.selected_road:
            self.hit(25, 130, 344, 474, "overlay")
            if self.comparing:
                draw_comparison(self)
            else:
                draw_inspector(self)
        self.drawing_overlay = False
        self.hit(24, 605, 912, 203, "overlay")
        self.vehicles()
        self.view.configure(
            cursor="hand2" if self.focus and self.focus != "overlay" else ""
        )

    def draw_tools(self, available):
        draw_controls(self)

    def vehicles(self):
        self.view.delete("traffic")
        self.view.delete("lanes")
        draw_traffic(self, HEADER)
        draw_lanes(self)
        self.view.tag_raise("overlay")


if __name__ == "__main__":
    launch(IncidentMap, guided=True)
