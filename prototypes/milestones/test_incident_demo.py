"""Drive the same controller as the interactive map without opening a window."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

from incident import LaneBody
from incident_demo import IncidentMap
from incident_panel import display_pose, map_point
from motion import STEPS
from playtest_events import PlaytestReader
from test_bridge import advance
from traffic import SECOND_NS


class HeadlessIncident(IncidentMap):
    def __init__(self, folder):
        self.demo = True
        self.seed = 42
        self.trace_enabled = True
        self.trace_dir = folder
        self.scale = 1
        self.view = MagicMock()
        self.reset()

    def draw(self):
        pass


class IncidentDemoTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = HeadlessIncident(Path(temp.name))
        self.addCleanup(self.app.finish_trace, "window_close")
        self.reader = PlaytestReader(Path(temp.name), self.app.session_id)

    def go(self, tick):
        app = self.app
        if app.clock.paused:
            app.act(" ")
        while app.city.tick < tick:
            self.assertFalse(app.clock.paused)
            advance(app)
        self.assertTrue(app.clock.paused)
        self.assertEqual(app.reading.substep, STEPS)

    def latest(self):
        assert self.app.trace is not None
        assert self.app.trace.path is not None
        return json.loads(self.app.trace.path.read_bytes().splitlines()[-1])

    def test_guided_incident_compared_with_open_run(self):
        app = self.app
        self.assertEqual(app.built, {"freeway"})
        self.assertEqual(self.latest()["scenario"], "blocked_lane")
        self.go(12)
        self.assertIn("paused tick=12", self.reader.poll()[0])
        app.act("toggle_lane")
        self.assertTrue(self.latest()["displayed"]["incident"]["requested"])
        self.assertFalse(app.sample.blocked)
        advance(app)
        self.assertEqual(app.city.tick, 12)
        self.go(36)
        self.assertEqual(app.at_36, 45)
        self.assertTrue(app.sample.blocked)
        self.assertGreater(app.sample.queued, 0)
        report = self.reader.poll()[0]
        self.assertIn("right_lane=blocked", report)
        self.assertIn("finish_line=bridge_entry", report)
        app.act("toggle_lane")
        self.go(60)
        self.assertEqual(app.sample.queued, 0)
        incident = app.results()
        self.assertEqual(incident["merges"], 14)
        self.assertIn("complete tick=60", self.reader.poll()[0])
        app.act("restart")
        self.assertFalse(app.flow.requested)
        self.go(12)
        self.go(60)
        self.assertTrue(app.comparing and app.matched)
        self.assertEqual(app.baseline_extra, incident)
        self.assertEqual(app.at_36, 51)
        self.assertEqual(incident["completed"], app.results()["completed"])
        self.assertGreater(incident["wait"], app.results()["wait"])
        comparison = self.latest()["comparison"]
        self.assertEqual(comparison["incident_current"], app.results())
        self.assertEqual(comparison["incident_baseline"], incident)
        self.assertIn("baseline_at_36=45 current_at_36=51", self.reader.poll()[0])
        app.act("toggle_lane")
        self.assertFalse(app.flow.requested)

    def test_interpolated_truck_and_committed_trace(self):
        app = self.app
        self.go(12)
        app.act("toggle_lane")
        app.act(" ")
        for _ in range(24):
            advance(app)
            for i, frame in enumerate(app.flow.frames[:-1]):
                for _, body in frame.bodies.values():
                    if (
                        body.trip.kind != "truck"
                        or not 0 < cast(LaneBody, body).lateral < 1
                    ):
                        continue
                    app.clock.progress_ns = round((i + 0.5) * SECOND_NS / STEPS)
                    app.show_sample()
                    app.act(" ")
                    live = self.latest()["displayed"]
                    row = next(v for v in live["vehicles"] if v["id"] == body.trip.id)
                    front, rear, offset = display_pose(app, body)
                    self.assertEqual(
                        (front, rear, offset),
                        (
                            row["rendered_front"],
                            row["rendered_rear"],
                            row["rendered_lateral"],
                        ),
                    )
                    assert offset is not None
                    self.assertLess(offset, cast(LaneBody, body).lateral)
                    self.assertEqual(
                        row["rendered_front_xy"], list(map_point(front, offset))
                    )
                    self.assertEqual(
                        row["rear_xy"],
                        list(map_point(body.rear, cast(LaneBody, body).lateral)),
                    )
                    self.assertGreater(front, body.front)
                    assert app.trace is not None
                    assert app.trace.path is not None
                    records = [
                        json.loads(line)
                        for line in app.trace.path.read_bytes().splitlines()
                    ]
                    committed = next(
                        r for r in reversed(records) if r["event"] == "tick_snapshot"
                    )
                    self.assertEqual(len(committed["lane_steps"]), STEPS)
                    self.assertTrue(committed["incident"]["blocked"])
                    self.assertTrue(
                        all(
                            v["road"] == "freeway"
                            for r in records
                            if r["event"] == "tick_snapshot"
                            for v in r["exits"]
                        )
                    )
                    return
        self.fail("No truck merged during this incident")

    def test_controls_at_half_scale_and_slow_playback(self):
        app = self.app
        app.scale = 0.5
        IncidentMap.draw(app)
        for y, action in [(490, "toggle_lane"), (545, "slow")]:
            self.assertEqual(
                app.target(SimpleNamespace(x=550, y=y * app.scale)), action
            )
        app.act("slow")
        app.act(" ")
        advance(app)
        self.assertEqual(app.city.tick, 0)
        advance(app, 3 * SECOND_NS)
        self.assertEqual(app.city.tick, 1)
        app.act("2")
        self.assertFalse(app.slow)
        self.assertEqual(app.clock.speed, 2)


if __name__ == "__main__":
    unittest.main()
