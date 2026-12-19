"""Compare a warning before the last exit with the same news after the fork."""

from bridge import HEADER, BridgeMap, launch
from corridor import LINKS
from incident import BLOCK_END, BLOCK_START
from incident_panel import draw_corridor, draw_traffic
from inspector import draw_inspector
from motion import STEPS
from traffic import RUN_LENGTH
from warning import EARLY_TICK, FORK_TICK, LATE_TICK, WarningFlow, make_city
from warning_view import draw_marker, draw_queues, draw_report, draw_route, draw_tools


class WarningMap(BridgeMap):
    """Follow one driver through the same closure with two warning times."""

    panel_heading = "Last exit"
    trip_labels = ("Cars in", "Trucks in")
    reference = None

    def window_title(self):
        return "CitiesSpire  ·  Bay Bridge  ·  Last exit"

    def reset(self):
        if getattr(self, "city", None) and self.city.tick == RUN_LENGTH:
            self.reference = self.results()
        super().reset()

    def setup_traffic(self):
        self.city = make_city(self.seed)
        self.flow = WarningFlow(self.seed)
        self.tracked_id = self.flow.target_id
        self.sample = self.flow.initial_sample()
        self.built = {"surface", "freeway"}
        self.run_label = "Late" if self.baseline_label == "Early" else "Early"
        self.locked = False
        self.peaks = {"surface": 0, "freeway": 0}

    def visible_roads(self):
        return {key: LINKS[key] for key in ("surface", "freeway")}

    def trip_summary(self, *, displayed=False):
        flow = self.flow
        finish = flow.departure_tick
        # The engine has committed the whole tick. Don't reveal arrival
        # during playback until that exit is actually visible.
        if (
            displayed
            and finish == self.city.tick
            and not any(t.id == self.tracked_id for t in self.sample.departures)
        ):
            finish = None
        travel_ticks = None
        if finish is not None:
            assert flow.arrival_tick is not None
            assert flow.departure_substep is not None
            travel_ticks = finish - flow.arrival_tick + flow.departure_substep / STEPS
        return {
            "id": self.tracked_id,
            "slot": flow.target_slot,
            "timing": self.run_label,
            "report_tick": flow.report_tick,
            "reported_block": flow.reported_block,
            "fork_tick": flow.arrival_tick,
            "route": flow.route,
            "reason": flow.decision.reason if flow.decision else None,
            "bridge_tick": finish,
            "bridge_substep": flow.departure_substep if finish is not None else None,
            "travel_ticks": travel_ticks,
        }

    def results(self):
        return {**self.trip_summary(), "queue_peaks": dict(self.peaks)}

    def comparison_data(self):
        data = super().comparison_data()
        if self.city.tick == RUN_LENGTH and self.matched:
            data.update(reference_trip=self.reference, current_trip=self.results())
        return data

    def displayed_summary(self, include_vehicles=False):
        return dict(
            super().displayed_summary(include_vehicles),
            warning=self.trip_summary(displayed=True),
            incident={"blocked": self.sample.blocked, "merges": self.sample.merges},
        )

    def trace_event(self, event, **payload):
        if event == "run_start":
            payload.update(
                scenario="last_exit",
                work_zone=[BLOCK_START, BLOCK_END],
                fork_tick=FORK_TICK,
                warning_options=[EARLY_TICK, LATE_TICK],
            )
            payload["road_measurements"]["completed"] = (
                "trips reaching the bridge entrance via this road"
            )
        elif event == "tick_snapshot":
            payload.update(
                warning=self.trip_summary(),
                incident={
                    "blocked": self.flow.frames[-1].blocked,
                    "merges": self.flow.frames[-1].merges,
                },
            )
        super().trace_event(event, **payload)

    def on_tick(self):
        for road in self.peaks:
            self.peaks[road] = max(
                self.peaks[road], max(s.roads[road].stopped for s in self.readings)
            )
        if self.city.tick == EARLY_TICK:
            return "warning_choice"
        if self.city.tick == LATE_TICK:
            if self.run_label == "Late":
                self.flow.warn(LATE_TICK)
            return "warning_route"
        return None

    def act(self, action):
        if action in ("surface", "freeway", "ramp", "congestion"):
            return
        if action in ("Early", "Late"):
            if not self.locked:
                self.run_label = action
                self.trace_event(
                    "action",
                    control="warning_timing",
                    action=action,
                    displayed=self.displayed_summary(),
                )
                self.draw()
            return
        if (
            action == " "
            and self.city.tick == EARLY_TICK
            and self.clock.paused
            and not self.locked
        ):
            self.locked = True
            if self.run_label == "Early":
                self.flow.warn(EARLY_TICK)
        super().act(action)

    def draw_tools(self, available):
        draw_tools(self)

    def draw(self):
        self.drawing_overlay = False
        self.view.delete("ui")
        self.actions = []
        draw_route(self)
        draw_corridor(self, "Last exit")
        self.draw_header()
        self.draw_panel([])
        self.drawing_overlay = True
        draw_queues(self)
        if self.selected_road:
            self.hit(25, 130, 344, 474, "overlay")
            draw_inspector(self)
        else:
            draw_report(self)
        self.drawing_overlay = False
        self.vehicles()
        self.view.configure(
            cursor="hand2" if self.focus and self.focus != "overlay" else ""
        )

    def vehicles(self):
        self.view.delete("traffic")
        draw_traffic(self, HEADER)
        draw_marker(self, HEADER)
        self.view.tag_raise("overlay")


if __name__ == "__main__":
    launch(WarningMap, guided=True)
