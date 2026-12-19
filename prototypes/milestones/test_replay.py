"""Exercise actual worker scheduling and the first-difference report."""

import json
import unittest
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from playtest_events import PlaytestReader
from replay import compare, paired, simulate
from replay_demo import run_suite
from replay_inputs import ReplayCase, suite
from run_trace import RunTrace
from warning import WarningFlow


class WorkerReplayTests(unittest.TestCase):
    def test_custom_flow_fields_participate_in_replay(self):
        @dataclass(frozen=True)
        class Reading:
            value: int

        class CustomFlow(WarningFlow):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.decisions = defaultdict(lambda: Reading(1))
                self.city_feed = Reading(2)
                self.forecasts = {"custom": 3}

        case = suite()[2]
        run = simulate(case, 1, flow_factory=CustomFlow)
        first = run.ticks[0]
        self.assertTrue(first["decisions"])
        self.assertEqual(next(iter(first["decisions"].values())), {"value": 1})
        self.assertEqual(first["city_feed"], {"value": 2})
        self.assertEqual(first["forecasts"], {"custom": 3})
        changed = deepcopy(run)
        changed.ticks[0]["forecasts"] = {"custom": 4}
        self.assertEqual(
            compare(case, run, changed)["difference"]["field"], "forecasts.custom"
        )

    def test_four_matched_cases_and_window_telemetry(self):
        with TemporaryDirectory() as temp:
            trace = RunTrace(42, True, Path(temp))
            reader = PlaytestReader(Path(temp), trace.session_id)
            results, summary = run_suite(suite(), 4, trace)
            self.assertEqual(summary["matched_ticks"], 240)
            self.assertEqual(summary["total_ticks"], 240)
            self.assertIsNone(summary["first_divergence"])
            assert trace.path is not None
            records = [
                json.loads(line) for line in trace.path.read_bytes().splitlines()
            ]
            checkpoints = reader.poll()
            self.assertEqual(len(checkpoints), 1)
            self.assertIn("replay_matched_ticks=240", checkpoints[0])
            self.assertEqual(reader.poll(), [])
            ticks = [r for r in records if r["event"] == "replay_tick"]
            self.assertEqual(len(ticks), 240)
            self.assertTrue(
                all(
                    len(r["reference"]["steps"]) == 12
                    and r["matched"]
                    and r["candidate"] is None
                    for r in ticks
                )
            )
            for (r, timeline), wait in zip(
                results, [10, 96 + 10 / 12, 40.75, 45.5], strict=True
            ):
                self.assertEqual(r["completed"], 87)
                self.assertAlmostEqual(r["wait"], wait)
                self.assertEqual(r["one"]["workers_used"], 1)
                self.assertEqual(r["many"]["workers_used"], 4)
                self.assertGreater(r["many"]["jobs"], r["one"]["jobs"])
                self.assertIsNone(r["difference"])
                for key, col in (("one", 4), ("many", 5)):
                    times = [row[col] for row in timeline]
                    self.assertEqual(max(times), r[key]["worst_ms"])
                    self.assertEqual(times.index(max(times)) + 1, r[key]["worst_tick"])
            self.assertEqual(results[2][0]["choice"]["route"], "surface")
            self.assertEqual(results[3][0]["choice"]["route"], "freeway")
            self.assertEqual(
                results[2][0]["choice"]["driver"], results[3][0]["choice"]["driver"]
            )

    def test_non_final_divergence_and_timing_independence(self):
        case = suite()[1]
        one = simulate(case, 1)
        other = deepcopy(one)
        other.durations[0] += 1_000_000_000
        self.assertIsNone(compare(case, one, other)["difference"])
        step = other.ticks[16]["steps"][3]
        ident = next(iter(step["occupancy"]))
        step["occupancy"][ident]["lane"] = 9
        other.ticks[40]["events"]["awards"].append("unexpected")
        report = compare(case, one, other)
        self.assertEqual(report["matched_ticks"], 58)
        diff = report["difference"]
        self.assertEqual((diff["tick"], diff["first_different_substep"]), (17, 4))
        self.assertEqual(diff["field"], f"steps[3].occupancy.{ident}.lane")
        self.assertEqual(diff["many"], 9)
        self.assertNotEqual(diff["one"], 9)
        other.ticks.pop()
        with self.assertRaises(ValueError):
            compare(case, one, other)

    def test_custom_commands_and_seed(self):
        commands = ((0, "build_freeway"), (5, "block_right"), (23, "clear_right"))
        case = ReplayCase("Custom trace", 19, "blocked_lane", commands)
        result = paired(case, 3)
        self.assertEqual(result["matched_ticks"], 60)
        self.assertEqual(result["case"]["seed"], 19)
        self.assertEqual(result["case"]["commands"], commands)
        ticks = simulate(case, 1).ticks
        self.assertFalse(ticks[4]["merge"]["requested"])
        self.assertTrue(ticks[5]["merge"]["requested"])
        self.assertFalse(ticks[23]["merge"]["requested"])
        for n in [0, 1, 65]:
            with self.assertRaises(ValueError):
                paired(case, n)


if __name__ == "__main__":
    unittest.main()
