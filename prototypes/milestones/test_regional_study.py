"""Two-way controls, real routes, matched playback and bounded feedback."""

import json
import unittest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from first_flow import STEPS, TICKS
from first_network import REVERSE, SOUTH, example
from first_study import Experiment, study
from playtest_events import PlaytestReader
from regional_panel import trip_status


class RegionalStudyTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_data = Experiment(42, folder.name, two_way=True)
        self.addCleanup(self.run_data.finish, "window_close")
        assert self.run_data.session is not None
        self.reader = PlaytestReader(Path(folder.name), self.run_data.session)

    def test_all_direction_restrictions_on_real_lanes(self):
        for flags in product((False, True), repeat=4):
            plan = example(True)
            self.assertEqual(plan.hub, (616, 424))
            for closed, key in zip(flags, SOUTH + REVERSE, strict=True):
                if closed:
                    plan = plan.toggle(key)
            frames = study(42, plan, False)
            left = [d["slot"] for frame in frames for d in frame["departures"]]
            eligible = [
                t["slot"] for t in self.run_data.trips if t["route"] in plan.routes
            ]
            self.assertCountEqual(left, eligible)
            self.assertEqual(frames[-1]["unserved"], 6 * sum(flags))
            self.assertEqual(frames[-1]["unfinished"], 0)
            for frame in frames:
                for row in frame["vehicles"]:
                    self.assertIn(row["route"], plan.routes)
                    self.assertIn(row["slot"], eligible)
                    self.assertNotEqual(row["origin"], row["destination"])

    def test_follow_each_type_through_arrival_and_edit(self):
        p = self.run_data
        for direction, kind in product(("north", "south"), ("car", "truck")):
            p.follow(direction, kind)
            slots = set()
            for _ in range(6):
                assert p.tracked is not None
                trip = p.trips[p.tracked]
                self.assertEqual((trip["direction"], trip["kind"]), (direction, kind))
                slots.add(p.tracked)
                p.follow(direction, kind)
            self.assertEqual(len(slots), 6)
        p.follow("south", "car")
        assert p.tracked is not None
        trip = p.trips[p.tracked]
        self.assertTrue(p.tracked_body)
        self.assertEqual(trip_status(p, trip), "Stopped")
        p.advance()
        self.assertEqual(trip_status(p, trip), "Trip finished")
        p.edit(p.plan.toggle(trip["route"]), "rule")
        self.assertEqual(p.tracked, trip["slot"])
        self.assertEqual(trip_status(p, trip), "No legal route")
        p.undo()
        self.assertTrue(p.tracked_body)
        self.assertEqual(p.frame["requested"], 24)

    def test_matched_before_and_directional_peaks(self):
        p = self.run_data
        original = p.frames
        p.edit(p.plan.toggle("i280"), "rule")
        assert p.trace.path is not None
        self.assertEqual(
            p.trips, json.loads(p.trace.path.read_text().splitlines()[0])["demand"]
        )
        for i in (1, 17, 34, 89, 90):
            while p.step < i * STEPS:
                p.advance(i * STEPS - p.step)
            assert p.before is not None
            self.assertEqual(p.before["groups"], original[p.step]["groups"])
            self.assertEqual(p.before["peak"], original[p.step]["peak"])
        assert p.before is not None
        self.assertEqual((p.before["completed"], p.frame["completed"]), (24, 18))
        for key, group in p.frame["groups"].items():
            self.assertEqual(
                group["peak"], max(frame["groups"][key]["queued"] for frame in p.frames)
            )
            expected = 3 if key.startswith("north") else 6
            self.assertEqual(group["completed"], expected)
            self.assertEqual(group["unserved"], 6 - expected)
        self.assertEqual(p.frame["peak"], max(f["queued"] for f in p.frames))
        self.assertEqual(p.before["waiting"], 139.25)
        self.assertAlmostEqual(p.frame["waiting"], 17 + 10 / 12)

    def test_guides_and_trace_match_actual_opposite_lane(self):
        p = self.run_data
        p.follow("south", "car")
        p.advance(TICKS * STEPS)
        self.assertIn("road_tracked=2", self.reader.poll()[0])
        assert p.tracked_body is not None
        self.assertTrue(p.tracked_body["reserved"])
        self.assertEqual(p.tracked_body["origin"], "bridge")
        p.advance(TICKS * STEPS)
        self.assertEqual(
            next(v for v in p.frame["vehicles"] if v["reserved"])["kind"], "truck"
        )
        p.advance()
        [message] = self.reader.poll()
        self.assertIn("complete tick=90", message)
        self.assertIn("south_truck_completed=6", message)
        self.assertIn("north_car_completed=6", message)
        assert p.trace.path is not None
        rows = [json.loads(line) for line in p.trace.path.read_text().splitlines()]
        self.assertEqual(rows[0]["scenario"], "regional")
        self.assertEqual(
            sum(row["event"] == "road_frame" for row in rows), TICKS * STEPS
        )
        for row in rows:
            for v in row["sample"]["vehicles"]:
                if v["origin"] == "bridge":
                    self.assertEqual(
                        tuple(v["front_xy"]), p.plan.point(v["route"], v["front"])
                    )

    def test_sanitized_feedback(self):
        self.run_data.trace.emit(
            "action",
            3,
            control="pause",
            first_road={
                "allowed": ["us101", "arbitrary prose"],
                "tracked": False,
                "groups": {
                    "south_car": {
                        "completed": 5,
                        "peak": -1,
                        "waiting": "private",
                        "other": 1,
                    },
                    "x": {"waiting": 1},
                },
            },
        )
        [message] = self.reader.poll()
        self.assertTrue(message.endswith("paused tick=3 south_car_completed=5"))


if __name__ == "__main__":
    unittest.main()
