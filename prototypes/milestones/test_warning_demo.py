"""Replay the last-exit demo and cross-check its map, alerts and JSON."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock

from motion import STEPS
from playtest_events import PlaytestReader
from test_bridge import advance
from traffic import SECOND_NS
from warning_demo import WarningMap


class TestMap(WarningMap):
    def __init__(self, folder):
        self.demo = True
        self.seed = 42
        self.trace_enabled = True
        self.trace_dir = folder
        self.view = MagicMock()
        self.scale = 0.5
        self.reset()

    def draw(self):
        pass


class GuidedWarnings(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = TestMap(Path(temp.name))
        self.addCleanup(self.app.finish_trace, "window_close")
        self.reader = PlaytestReader(Path(temp.name), self.app.session_id)

    def run_to_pause(self, tick):
        app = self.app
        self.assertTrue(app.clock.paused)
        app.act(" ")
        while app.city.tick < tick:
            self.assertFalse(app.clock.paused)
            advance(app)
        self.assertTrue(app.clock.paused)
        self.assertEqual(app.reading.substep, STEPS)
        notices = self.reader.poll()
        self.assertEqual(len(notices), 1)
        self.assertIn(f"tick={tick} ", notices[0])
        return notices[0]

    def rows(self):
        assert self.app.trace is not None
        assert self.app.trace.path is not None
        return [
            json.loads(line) for line in self.app.trace.path.read_bytes().splitlines()
        ]

    def test_matched_reports_and_actual_exit_geometry(self):
        app = self.app
        previous = None
        for timing, t, route, finish, step in [
            ("Early", 28, "surface", 34, 5),
            ("Late", 32, "freeway", 35, 1),
        ]:
            self.assertEqual(app.run_label, timing)
            self.assertIn("trip_slot=60", self.run_to_pause(28))
            self.assertIsNone(app.flow.report_tick)
            self.assertIn("trip_route=" + route, self.run_to_pause(32))
            self.assertEqual(app.sample.bodies[app.tracked_id][0], route)
            self.assertEqual(app.flow.report_tick, t)
            self.assertTrue(app.flow.reported_block)
            self.assertTrue(app.sample.blocked)
            app.act("Late" if timing == "Early" else "Early")
            self.assertEqual(app.run_label, timing)
            notice = self.run_to_pause(60)
            rows = self.rows()
            self.assertEqual(rows[0]["scenario"], "last_exit")
            last = rows[-1]
            trip = last["displayed"]["warning"]
            self.assertEqual(trip["bridge_tick"], finish)
            self.assertEqual(trip["bridge_substep"], step)
            exit_row = next(
                v
                for r in rows
                if r["event"] == "tick_snapshot"
                for v in r["exits"]
                if v["id"] == app.tracked_id
            )
            self.assertEqual(exit_row["road"], route)
            self.assertEqual("lane" in exit_row, route == "freeway")
            if previous is None:
                previous = app.results()
                app.act("restart")
        self.assertTrue(app.matched)
        self.assertIn("previous_route=surface", notice)
        self.assertEqual(last["comparison"]["reference_trip"], previous)
        self.assertEqual(last["comparison"]["current_trip"], app.results())
        self.assertEqual(previous["id"], trip["id"])
        self.assertAlmostEqual(
            trip["travel_ticks"] - previous["travel_ticks"], 8 / STEPS
        )
        self.assertEqual(previous["queue_peaks"], {"surface": 1, "freeway": 4})
        self.assertEqual(app.peaks, {"surface": 1, "freeway": 5})
        assert app.baseline is not None
        self.assertGreater(
            app.baseline.roads["surface"].wait, app.reading.roads["surface"].wait
        )

    def test_choice_and_arrival_are_visible_at_correct_time(self):
        app = self.app
        self.run_to_pause(28)
        WarningMap.draw(app)
        action = app.target(SimpleNamespace(x=550, y=275))
        self.assertEqual(action, "Late")
        app.act(action)
        self.run_to_pause(32)
        app.act(" ")
        for _ in range(3):
            advance(app)
        self.assertEqual(app.flow.departure_tick, 35)
        self.assertIsNone(app.displayed_summary()["warning"]["bridge_tick"])
        app.clock.progress_ns = SECOND_NS // 2
        app.show_sample()
        self.assertEqual(app.displayed_summary()["warning"]["bridge_tick"], 35)

    def test_partial_restart_and_different_seed_never_pair_unmatched_trips(self):
        app = self.app
        for tick in (28, 32, 60):
            self.run_to_pause(tick)
        app.act("restart")
        self.run_to_pause(28)
        app.seed = 99
        app.act("restart")
        self.assertIn("restarted tick=28", self.reader.poll()[0])
        self.assertEqual(app.run_label, "Late")
        for tick in (28, 32, 60):
            self.run_to_pause(tick)
        self.assertFalse(app.matched)
        self.assertNotIn("reference_trip", app.comparison_data())


if __name__ == "__main__":
    unittest.main()
