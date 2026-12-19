"""End-to-end checks of edited road geometry, movement and comparison evidence."""

import json
import tempfile
import unittest
from itertools import pairwise
from math import dist
from pathlib import Path

from first_flow import BRAKING, OPEN_TICK, RELEASE_TICK, STEPS, TICKS
from first_network import BRIDGE, DEFAULT, HUB, SOUTH, TIPS, Plan, arm, example
from first_study import Experiment, guide_steps, study
from first_terrain import is_land
from playtest_events import PlaytestReader


class EditorTests(unittest.TestCase):
    def test_only_snapped_and_permitted_paths_carry_trips(self):
        bare = Plan()
        self.assertFalse(bare.routes)
        with self.assertRaises(ValueError):
            bare.draw("us101", (81, 212))
        with self.assertRaises(ValueError):
            bare.draw(BRIDGE, TIPS[BRIDGE])
        with self.assertRaises(ValueError):
            bare.toggle("us101")
        custom = bare.draw("us101", (546, 403))
        self.assertEqual(custom.hub, (544, 400))
        with self.assertRaises(ValueError):
            custom.draw(BRIDGE, DEFAULT)
        south = custom.draw(HUB, TIPS["i280"])
        self.assertFalse(south.routes)
        connected = south.draw(BRIDGE, (547, 393))
        self.assertEqual(set(connected.routes), set(SOUTH))
        banned = connected.toggle("i280")
        self.assertTrue(banned.connected("i280"))
        self.assertEqual(list(banned.routes), ["us101"])
        self.assertFalse(banned.toggle("us101").routes)
        self.assertEqual(banned.toggle("i280"), connected)
        self.assertEqual(connected.draw(HUB, DEFAULT), example())
        self.assertEqual(
            bare.draw(BRIDGE, TIPS["i280"]).draw("us101", DEFAULT), example()
        )

    def test_every_allowed_junction_keeps_the_arms_on_land(self):
        for x in range(520, 625, 8):
            for y in range(352, 489, 8):
                for key in TIPS:
                    self.assertTrue(
                        all(is_land(*p) for p in arm(key, (x, y))), (key, x, y)
                    )

    def test_real_geometry_joins_and_movement_at_build_limits(self):
        for hub in (DEFAULT, (520, 352), (520, 488), (624, 352), (624, 488)):
            plan = Plan(hub, frozenset(TIPS))
            for approach, box, exit_path in plan.routes.values():
                self.assertLess(dist(approach.at(approach.length), box.at(0)), 1e-8)
                self.assertLess(dist(box.at(box.length), exit_path.at(0)), 1e-8)
            self.assertEqual(plan.routes["us101"][-1], plan.routes["i280"][-1])
            frames = study(42, plan, True)
            for before, after in pairwise(frames):
                old = {car["slot"]: car for car in before["vehicles"]}
                for car in after["vehicles"]:
                    if car["slot"] not in old:
                        continue
                    previous = old[car["slot"]]
                    self.assertLessEqual(
                        previous["speed"] - car["speed"], BRAKING / STEPS + 1e-8
                    )
                    for end in ("front", "rear"):
                        p = plan.point(car["origin"], car[end])
                        q = plan.point(car["origin"], previous[end])
                        self.assertLessEqual(dist(p, q), car["speed"] / STEPS + 1e-8)
            self.assertEqual(frames[-1]["completed"], 20)

    def test_guides_show_two_contenders_then_one_claim_and_a_locked_truck(self):
        plan = example()
        routes = plan.lengths()
        frames = study(42, plan, True)
        guides = guide_steps(frames, True)
        assert len(guides) == 3
        first, second, third = guides
        self.assertEqual(first, (RELEASE_TICK - 1) * STEPS)
        self.assertEqual(second, (OPEN_TICK - 1) * STEPS)
        self.assertTrue(frames[first]["blocked"])
        self.assertIsNone(frames[first]["owner"])
        contenders = {
            v["origin"]
            for v in frames[first]["vehicles"]
            if v["front"] == routes[v["origin"]][0]
        }
        self.assertEqual(contenders, set(SOUTH))
        claims = set()
        for frame in frames[RELEASE_TICK * STEPS : OPEN_TICK * STEPS]:
            self.assertTrue(frame["one_space"])
            for v in frame["vehicles"]:
                if v["front"] > routes[v["origin"]][0]:
                    claims.add(v["slot"])
        self.assertEqual(len(claims), 1)
        self.assertIsNone(frames[second]["owner"])
        car = next(v for v in frames[third]["vehicles"] if v["reserved"])
        boundary = sum(routes[car["origin"]][:2])
        self.assertEqual(car["kind"], "truck")
        self.assertLess(car["rear"], boundary)
        self.assertGreater(car["front"], boundary)
        self.assertEqual(car["lane"], 1)
        self.assertEqual(frames[third]["locked"], frames[third - 1]["locked"] + 1)


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = Experiment(42, folder.name)
        self.addCleanup(self.p.finish, "window_close")
        assert self.p.session is not None
        self.reader = PlaytestReader(Path(folder.name), self.p.session)

    def test_matched_edits_and_undo(self):
        p = self.p
        p.edit(example(), "draw")
        p.toggle()
        with self.assertRaises(ValueError):
            p.edit(Plan(), "clear")
        p.advance(4)
        p.toggle()
        p.edit(p.plan.toggle("i280"), "rule")
        self.assertEqual(p.step, 0)
        self.assertEqual(p.frame["unserved"], 10)
        p.advance()
        assert p.before is not None
        self.assertEqual(p.before["completed"], 20)
        self.assertEqual(p.frame["completed"], 10)
        self.assertEqual(p.frame["cars"], 5)
        self.assertEqual(p.frame["trucks"], 5)
        self.assertEqual(p.before["waiting"], 411.5)
        self.assertEqual(p.frame["waiting"], 102.75)
        p.undo()
        self.assertEqual(p.plan, example())
        p.advance()
        assert p.before is not None
        self.assertEqual(p.before["unserved"], 10)
        self.assertEqual(p.frame["unserved"], 0)
        p.edit(p.plan, "exit", blocked=False)
        self.assertEqual(len(p.holds), 1)
        p.advance()
        assert p.before is not None
        self.assertLess(p.frame["waiting"], p.before["waiting"])
        self.assertEqual(p.frame["completed"], p.before["completed"])

    def test_reader_follows_each_guide_and_traces_skipped_steps(self):
        p = self.p
        p.edit(example(), "example")
        self.assertEqual(self.reader.poll(), [])
        first_id = p.trace.run_id
        for expected in ("road_blocked=1", "road_one_space=1", "road_owner=2"):
            p.toggle()
            p.advance(TICKS * STEPS)
            self.assertFalse(p.running)
            [pause] = self.reader.poll()
            self.assertIn(" paused ", pause)
            self.assertIn(expected, pause)
        p.advance()
        [completed] = self.reader.poll()
        self.assertIn("road_completed=20", completed)
        self.assertIn("road_locked=20", completed)
        self.assertNotIn("reserved lane", completed)
        assert p.trace.path is not None
        rows = [json.loads(row) for row in p.trace.path.read_text().splitlines()]
        frames = [r for r in rows if r["event"] == "road_frame"]
        self.assertEqual(len(frames), TICKS * STEPS)
        self.assertEqual(rows[-1]["reason"], "complete")
        for i, row in enumerate(frames, 1):
            self.assertEqual(
                divmod(i, STEPS), (row["tick"], row["first_road"]["substep"])
            )
        p.restart()
        self.assertNotEqual(p.trace.run_id, first_id)
        self.assertEqual(p.session, self.reader.session_id)
        p.advance(1)
        p.finish("window_close")
        [message] = self.reader.poll()
        self.assertIn("closed tick=0", message)

    def test_feedback_is_numeric_and_bounded(self):
        self.p.trace.emit(
            "action",
            1,
            control="pause",
            first_road={
                "routes": 2,
                "locked": False,
                "queued": -1,
                "owner": "private",
                "test": 314,
            },
        )
        [message] = self.reader.poll()
        self.assertTrue(message.endswith("paused tick=1 road_routes=2"))


if __name__ == "__main__":
    unittest.main()
