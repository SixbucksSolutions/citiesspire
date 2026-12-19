"""Audit the illustrative budget against matched, completed traffic pairs."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from connected_study import Program, study
from playtest_events import PlaytestReader
from run_trace import RunTrace


class ConnectedStudyTests(unittest.TestCase):
    def test_default_capital_and_recurring_costs(self):
        bill = Program().budget(4, 65 / 12)
        self.assertEqual(bill["new_sensors"], 12000)
        self.assertEqual(bill["retrofits"], 30000)
        self.assertEqual(bill["capital"], 120000)
        self.assertEqual(bill["monthly"], 3000)
        self.assertEqual(bill["monthly_ticks_saved"], 65 / 3)
        self.assertAlmostEqual(bill["credits_per_tick"], 9000 / 65)

    def test_price_sensitivity_and_bounds(self):
        program = Program(
            new_segments=3,
            sensor_price=100,
            existing_segments=2,
            retrofit_price=150,
            center=600,
            monthly_it=50,
            months=12,
        )
        self.assertEqual(program.budget(1, 5)["credits_per_tick"], 30)
        self.assertEqual(program.budget(12, 5)["credits_per_tick"], 2.5)
        for net in (0, -1, None):
            self.assertIsNone(program.budget(4, net)["credits_per_tick"])
        for invalid in (True, 0, -1, 2.5):
            with self.assertRaises(ValueError):
                program.budget(invalid, 5)
            with self.assertRaises(ValueError):
                Program(months=invalid)  # pyright: ignore[reportArgumentType] - intentional runtime validation
        with self.assertRaises(ValueError):
            Program(center=-1)

    def test_real_feeds_prices_and_telemetry(self):
        with TemporaryDirectory() as folder:
            for percent, expected in [(30, 65 / 12), (0, 0), (100, -8.75)]:
                with self.subTest(percent=percent):
                    trace = RunTrace(42, True, Path(folder))
                    r = study(percent=percent, workers=2, trace=trace)
                    assert trace.path is not None
                    lines = trace.path.read_bytes().splitlines()
                    self.assertEqual(len(lines), 122)
                    self.assertEqual(
                        json.loads(lines[-1])["comparison"]["budget"], r["budget"]
                    )
                    summary = r["summary"]
                    self.assertEqual(summary["matched_ticks"], 120)
                    self.assertEqual(summary["net_ticks"], expected)
                    self.assertEqual(
                        (summary["paired"], summary["unfinished"]), (87, 3)
                    )
                    checkpoints = PlaytestReader(Path(folder), trace.session_id).poll()
                    self.assertEqual(len(checkpoints), 1)
                    self.assertIn("connected_city_delay=4", checkpoints[0])
                    self.assertIn("connected_crowd_delay=16", checkpoints[0])
                    self.assertNotIn("original route", checkpoints[0])
                    self.assertEqual(
                        "connected_credits_per_tick" in checkpoints[0], expected > 0
                    )
                    if expected > 0:
                        self.assertAlmostEqual(
                            summary["credits_per_tick"], 3000 / (4 * expected)
                        )
                        self.assertEqual(
                            (summary["faster"], summary["slower"]), (10, 4)
                        )
                        self.assertEqual(
                            (summary["crowd_diverted"], summary["city_diverted"]),
                            (3, 7),
                        )
                        self.assertGreater(
                            r["city"]["queues"]["surface"]["wait"],
                            r["crowd"]["queues"]["surface"]["wait"],
                        )
                    else:
                        self.assertIsNone(summary["credits_per_tick"])

    def test_no_projection_for_mismatched_replay(self):
        with patch(
            "connected_study.compare_feeds",
            return_value={
                "summary": {"matched_ticks": 119, "total_ticks": 120},
                "report": None,
            },
        ):
            r = study()
        self.assertNotIn("budget", r)
        self.assertNotIn("net_ticks", r["summary"])


if __name__ == "__main__":
    unittest.main()
