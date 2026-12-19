"""Map inspection and comparison integration without opening a native window."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from bridge import BADGES, HEADER, BridgeMap
from corridor import LINKS, US101
from motion import STEPS
from test_bridge import HeadlessBridge, advance, run_to
from traffic import SECOND_NS


class LayoutCanvas:
    """Exercise real map layout and hit registration without a display server."""

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class LayoutBridge(HeadlessBridge):
    def __init__(self):
        self.names = {key: key for key in BADGES}
        super().__init__()

    def draw(self):
        original = self.view
        self.view = LayoutCanvas()
        try:
            BridgeMap.draw(self)
        finally:
            self.view = original


class InspectionTests(unittest.TestCase):
    def start(self, window, route="surface", ramp=True):
        window.act(route)
        if ramp:
            window.act("ramp")
        window.act(" ")

    def finish(self, window):
        # Controller direct steps deliberately bypass demo pause at tick 40.
        for _ in range(60 - window.city.tick):
            window.step()

    def event(self, window, x, y):
        return SimpleNamespace(x=x * window.scale, y=y * window.scale)

    def test_polyline_selection_scales_and_unbuilt_links_remain_unselectable(self):
        window = LayoutBridge()
        for scale in (1, 0.875, 0.625, 0.5):
            window.scale = scale
            x, y = US101[2]
            self.assertEqual(
                window.target(self.event(window, x, y + HEADER)), "inspect:us101"
            )
            self.assertIsNone(window.target(self.event(window, 590, 380 + HEADER)))
        window.act("surface")
        x, y = LINKS["surface"][2]
        self.assertEqual(
            window.target(self.event(window, x, y + HEADER)), "inspect:surface"
        )
        window.act("inspect:surface")
        self.assertEqual(window.selected_road, "surface")

    def test_overlay_click_cannot_build_and_close_remains_accessible(self):
        window = LayoutBridge()
        window.act("comparison")
        # A deliberately underlying build action must lose to the overlay.
        window.actions.insert(0, (25, 130, 369, 604, "freeway"))
        window.click(self.event(window, 200, 400))
        self.assertEqual(window.city.route, "none")
        self.assertTrue(window.comparing)
        window.click(self.event(window, 330, 151))
        self.assertFalse(window.comparing)
        window.click(self.event(window, 180, 105))
        self.assertTrue(window.congestion)

    def test_reading_matches_displayed_substep_and_paused_sample(self):
        window = HeadlessBridge()
        self.start(window)
        run_to(window, 25)
        for index in (0, 4, 9):
            window.clock.progress_ns = (index * SECOND_NS + STEPS - 1) // STEPS
            window.show_sample()
            self.assertEqual(window.reading.substep, index)
            for road, reading in window.reading.roads.items():
                bodies = [
                    body for key, body in window.sample.bodies.values() if key == road
                ]
                self.assertEqual(reading.onmap, len(bodies))
                self.assertEqual(
                    reading.stopped, sum(body.speed == 0 for body in bodies)
                )
        window.act(" ")
        held = window.reading
        advance(window)
        self.assertIs(window.reading, held)

    def test_partial_restarts_preserve_baseline_and_comparison_reopens(self):
        window = HeadlessBridge()
        self.start(window)
        self.finish(window)
        baseline = window.reading
        window.act("restart")
        self.assertIs(window.baseline, baseline)
        self.start(window, "freeway")
        run_to(window, 10)
        window.act("restart")
        self.assertIs(window.baseline, baseline)
        self.start(window, "freeway")
        self.finish(window)
        self.assertTrue(window.matched)
        self.assertTrue(window.comparing)
        window.act("close_inspector")
        window.act("inspect:bridge")
        self.assertEqual(window.selected_road, "bridge")
        window.act("comparison")
        self.assertTrue(window.comparing)
        self.assertIsNone(window.selected_road)

    def test_demand_mismatch_rejects_comparison(self):
        window = HeadlessBridge()
        self.start(window)
        self.finish(window)
        window.act("restart")
        self.start(window, "freeway", ramp=False)
        self.finish(window)
        self.assertTrue(window.comparing)
        self.assertFalse(window.matched)

    def test_trace_contains_committed_and_displayed_readings_and_safe_closed_inspection(
        self,
    ):
        with TemporaryDirectory() as folder:
            window = HeadlessBridge.__new__(HeadlessBridge)
            window.trace_enabled = True
            window.trace_dir = Path(folder)
            HeadlessBridge.__init__(window)
            self.start(window)
            run_to(window, 20)
            window.clock.progress_ns = SECOND_NS // 2
            window.show_sample()
            window.act(" ")
            window.act("inspect:us101")
            assert window.trace is not None
            assert window.trace.path is not None
            rows = [
                json.loads(line) for line in window.trace.path.read_text().splitlines()
            ]
            self.assertEqual(rows[-1]["displayed"]["selected_road"], "us101")
            self.assertEqual(rows[-1]["displayed"]["road_stats"]["substep"], STEPS // 2)
            tick = next(
                row for row in reversed(rows) if row["event"] == "tick_snapshot"
            )
            self.assertEqual(tick["road_stats"]["substep"], STEPS)
            self.assertEqual(
                sum(r["onmap"] for r in tick["road_stats"]["roads"].values()),
                tick["counters"]["onmap"],
            )
            self.finish(window)
            self.assertTrue(window.trace.closed)
            content = window.trace.path.read_bytes()
            window.act("inspect:bridge")
            window.act("congestion")
            self.assertEqual(window.trace.path.read_bytes(), content)
            end = json.loads(content.splitlines()[-1])
            self.assertEqual(end["comparison"]["window"], [1, 60])
            self.assertTrue(end["comparison"]["complete"])


if __name__ == "__main__":
    unittest.main()
