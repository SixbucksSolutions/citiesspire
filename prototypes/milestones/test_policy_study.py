"""End-to-end checks for the two rule experiments and safe checkpoints."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from detour import Decision, stock
from example_policy import SurfaceLimit
from playtest_events import PlaytestReader
from policy_study import study
from run_trace import RunTrace


class PolicyStudyTests(unittest.TestCase):
    def test_matched_driver_and_bystanders(self):
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            result = study(42, SurfaceLimit(0), trace=trace)
            assert trace.path is not None
            records = [json.loads(row) for row in trace.path.read_bytes().splitlines()]
            notices = PlaytestReader(Path(folder), trace.session_id).poll()
        a, b = result["stock"], result["candidate"]
        self.assertEqual(a["case"], b["case"])
        self.assertEqual(a["choice"]["observation"], b["choice"]["observation"])
        self.assertEqual(
            (a["choice"]["route"], b["choice"]["route"]), ("surface", "freeway")
        )
        self.assertEqual(a["choice"]["report"], 28)
        self.assertEqual(b["choice"]["report"], 28)
        self.assertEqual(a["choice"]["observation"]["surface_count"], 1)
        self.assertNotEqual(a["choice"]["reason"], b["choice"]["reason"])
        self.assertEqual(
            (a["queues"]["freeway"]["peak"], b["queues"]["freeway"]["peak"]), (4, 5)
        )
        self.assertGreater(
            a["queues"]["surface"]["wait"], b["queues"]["surface"]["wait"]
        )
        self.assertEqual(result["summary"]["matched_ticks"], 120)
        report = result["report"]
        self.assertEqual(len(report["outcomes"]), 90)
        self.assertEqual(len(report["unfinished"]), 3)
        self.assertEqual(report["groups"]["surface"]["unchanged"], 14)
        self.assertEqual(report["groups"]["freeway"]["losers"], 9)
        self.assertEqual(report["groups"]["changed"]["net_saved"], -8 / 12)
        self.assertEqual(report["groups"]["total"]["net_saved"], -71 / 12)
        self.assertEqual(records[-1]["comparison"]["report"], report)
        self.assertEqual(sum(r["event"] == "policy_tick" for r in records), 120)
        self.assertEqual(len(notices), 1)
        self.assertIn("policy_losers=10", notices[0])
        self.assertNotIn(a["choice"]["reason"], notices[0])

    def test_relaxed_limit_keeps_route_and_elapsed_times(self):
        result = study(42, SurfaceLimit(1), workers=2)
        self.assertEqual(result["summary"]["changed"], 0)
        self.assertEqual(result["report"]["groups"]["total"]["unchanged"], 87)
        self.assertEqual(result["candidate"]["queues"], result["stock"]["queues"])

    def test_inconsistent_plugin_suppresses_comparison(self):
        decisions = iter(
            (Decision("freeway", "trial A"), Decision("surface", "trial B"))
        )
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            result = study(42, lambda obs: next(decisions), workers=2, trace=trace)
            self.assertTrue(trace.closed)
            self.assertIsNone(result["report"])
            self.assertEqual(result["candidate"]["difference"]["tick"], 30)
            self.assertLess(result["summary"]["matched_ticks"], 120)
            self.assertNotIn("ticks_gained", result["summary"])

    def test_an_external_policy_has_same_observations_in_both_replays(self):
        seen = []

        def custom(obs):
            seen.append(obs)
            return stock(obs)

        result = study(19, custom, workers=3)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(result["report"]["groups"]["total"]["net_saved"], 0)


if __name__ == "__main__":
    unittest.main()
