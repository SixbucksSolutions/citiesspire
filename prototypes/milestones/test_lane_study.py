"""End-to-end lane edit previews, same-step comparisons and playtest feedback."""

import json
import unittest
from itertools import pairwise
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory

import first_flow
import lane_flow
from first_network import HUB, example
from lane_controls import MOVEMENTS, Rules
from lane_study import LaneStudy, pose, preview, totals
from playtest_events import PlaytestReader


class LaneStudyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = directory.name
        self.p = LaneStudy(directory=self.folder)
        self.addCleanup(self.p.finish, "window_close")
        assert self.p.session is not None
        self.reader = PlaytestReader(Path(self.folder), self.p.session)

    def test_staging_preview_and_undo(self):
        p = self.p
        original = p.frames
        p.toggle()
        p.advance(8)
        first = p.trace.run_id
        p.stage(rules=Rules().connect("to_i280", 1, 2))
        self.assertFalse(p.running)
        self.assertIn("same exit", preview(p.draft.rules, p.requests)[1])
        p.advance()
        self.assertEqual(p.step, 8)
        with self.assertRaises(ValueError):
            p.apply()
        p.discard()
        self.assertEqual(p.trace.run_id, first)
        self.assertIs(original, p.frames)
        p.stage(rules=Rules().connect("to_i280", 2, 0))
        self.assertIn("6 of 28", preview(p.draft.rules, p.requests)[0])
        self.assertEqual(p.frame["unserved"], 0)
        p.apply()
        self.assertEqual(p.step, 0)
        self.assertNotEqual(p.trace.run_id, first)
        self.assertEqual(p.frame["unserved"], 6)
        p.advance()
        self.assertEqual(p.previous, totals(original[-1]))
        self.assertEqual(p.frame["completed"], 22)
        p.undo()
        self.assertEqual(p.frames, original)
        assert p.previous is not None
        self.assertEqual(p.previous["unserved"], 6)

    def test_each_movement_can_be_closed_without_a_phantom_route(self):
        p = self.p
        for key in MOVEMENTS:
            p.stage(rules=Rules().connect(key, 1, 0).connect(key, 2, 0))
            p.apply()
            expected = sum(t["route"] == key for t in p.requests)
            self.assertGreater(expected, 0)
            self.assertEqual(p.frame["unserved"], expected)
            self.assertEqual(p.frames[-1]["successful"], 28 - expected)
            self.assertFalse(
                any(v["route"] == key for f in p.frames for v in f["vehicles"])
            )

    def test_identical_start_position_then_legally_distinct_paths(self):
        p = self.p

        def samples():
            return [v for f in p.frames for v in f["vehicles"] if v["slot"] == 3]

        baseline = samples()
        self.assertEqual([p.holds[i] for i in sorted(p.holds)], ["change", "rear"])
        for a, b in pairwise(baseline):
            for old, new in zip(
                pose(p.case.rules, p.hub, a), pose(p.case.rules, p.hub, b), strict=True
            ):
                self.assertLessEqual(
                    dist(old, new), b["speed"] / first_flow.STEPS + 1e-7
                )
        p.stage(late=True)
        p.apply()
        self.assertEqual(
            pose(Rules(), p.hub, baseline[0]), pose(Rules(), p.hub, samples()[0])
        )
        self.assertTrue(all(v["in_lane"] == 1 for v in samples()))
        p.advance(9999)
        self.assertEqual(p.holds[p.step], "miss")
        self.assertEqual(p.frame["missed"], 1)
        p.advance()
        self.assertEqual(p.frame["successful"], 27)
        self.assertEqual(p.frame["completed"], 28)
        self.assertEqual(p.frame["unserved"], 0)
        late = p.frames
        p.stage(rules=Rules().connect("to_i280", 1, 1))
        p.apply()
        p.advance()
        self.assertEqual(p.frame["successful"], 28)
        self.assertEqual(p.frame["missed"], 0)
        self.assertLess(p.frame["spillback"], late[-1]["spillback"])
        self.assertTrue(all(v["in_lane"] == 1 for v in samples()))
        self.assertEqual(p.previous, totals(late[-1]))

    def test_seed_layout_and_road_bans_are_imported_as_a_copy(self):
        plan = example(True).draw(HUB, (544, 400)).toggle("to_i280")
        p = LaneStudy(43, plan=plan, directory=self.folder)
        self.addCleanup(p.finish, "window_close")
        self.assertEqual(p.hub, (544, 400))
        self.assertEqual(p.frame["unserved"], 6)
        self.assertEqual(p.requests, lane_flow.demand(43))
        p.stage(rules=Rules())
        p.apply()
        self.assertEqual(p.frame["unserved"], 0)
        self.assertEqual(plan.closed, {"to_i280"})

    def test_all_guide_and_skipped_frames_are_traced(self):
        p = self.p
        self.assertEqual(self.reader.poll(), [])
        for hold in sorted(p.holds):
            p.toggle()
            p.advance(9999)
            self.assertEqual(p.step, hold)
            self.assertFalse(p.running)
            [pause] = self.reader.poll()
            self.assertIn(f"paused tick={p.tick}", pause)
            self.assertIn("lane_probe_in=2", pause)
        p.advance()
        [complete] = self.reader.poll()
        self.assertIn("complete tick=90", complete)
        self.assertIn("lane_successful=28", complete)
        assert p.trace.path is not None
        rows = [
            json.loads(line)
            for line in p.trace.path.read_text(encoding="utf8").splitlines()
        ]
        self.assertEqual(rows[0]["demand"], p.requests)
        steps = [r for r in rows if r["event"] == "lane_frame"]
        self.assertEqual(len(steps), first_flow.STEPS * first_flow.TICKS)
        for i, row in enumerate(steps, 1):
            self.assertEqual(
                divmod(i, first_flow.STEPS), (row["tick"], row["lanes"]["substep"])
            )
        self.assertEqual(rows[-1]["reason"], "complete")
        p.stage(late=True)
        p.apply()
        p.advance()
        [message] = self.reader.poll()
        self.assertIn("lane_before_successful=28", message)
        self.assertIn("lane_successful=27", message)
        self.assertIn("lane_missed=1", message)

    def test_feedback_is_bounded_and_ignores_untrusted_fields(self):
        self.p.trace.emit(
            "action",
            1,
            control="pause",
            lanes={
                "owner": -1,
                "probe_in": True,
                "probe_route": "private",
                "waiting": "private",
                "before": {"successful": 26, "other": 2},
            },
        )
        [report] = self.reader.poll()
        self.assertTrue(report.endswith("paused tick=1 lane_before_successful=26"))


if __name__ == "__main__":
    unittest.main()
