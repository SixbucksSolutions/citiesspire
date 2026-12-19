"""Reproducibility, matching and interpretation for the guidance demo."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from adoption_study import study, trend
from playtest_events import PlaytestReader
from run_trace import RunTrace


class StudyTests(unittest.TestCase):
    def test_seed42_queues_matched_trips_and_one_automatic_notice(self):
        with TemporaryDirectory() as folder:
            trace = RunTrace(42, True, Path(folder))
            result = study(42, trace=trace)
            assert trace.path is not None
            rows = trace.path.read_bytes().splitlines()
            reader = PlaytestReader(Path(folder), trace.session_id)
            notices = reader.poll()
            self.assertEqual(reader.poll(), [])
        self.assertEqual(len(rows), 182)
        self.assertEqual(json.loads(rows[-1])["adoption"]["summary"], result["summary"])
        self.assertEqual(len(notices), 1)
        self.assertIn("adoption_seed=42", notices[0])
        self.assertIn("adoption30_warned=4", notices[0])
        self.assertIn("adoption100_diverted=10", notices[0])
        self.assertNotIn("original route", notices[0])
        summary = result["summary"]
        self.assertEqual(summary["matched_ticks"], 180)
        self.assertEqual(summary["common_completed"], 87)
        self.assertEqual(summary["common_saved"], [0, 118 / 12, 38 / 12])
        self.assertEqual(summary["pattern"], "smaller_gain")
        runs = result["runs"]
        baseline = runs[0]
        for row in runs:
            self.assertEqual(row["replay"]["case"], baseline["replay"]["case"])
            self.assertEqual(row["decisions"].keys(), baseline["decisions"].keys())
            self.assertEqual(len(row["report"]["unfinished"]), 3)
            self.assertEqual(row["report"]["groups"]["total"]["paired_completed"], 87)
            self.assertEqual(
                row["diverted"], row["report"]["groups"]["changed"]["paired_completed"]
            )
        self.assertEqual(
            [(r["guided"], r["warned"], r["diverted"]) for r in runs],
            [(0, 0, 0), (27, 4, 3), (90, 12, 10)],
        )
        self.assertEqual([r["queues"]["freeway"]["peak"] for r in runs], [5, 4, 4])
        self.assertGreater(
            runs[2]["queues"]["surface"]["wait"], runs[1]["queues"]["surface"]["wait"]
        )
        self.assertEqual(runs[2]["report"]["groups"]["surface"]["losers"], 1)

    def test_seed43_reverses_savings(self):
        result = study(43, workers=2)
        self.assertEqual(result["summary"]["pattern"], "sign_change")
        self.assertEqual(result["summary"]["common_saved"], [0, 146 / 12, -22 / 12])

    def test_no_result_on_replay_mismatch(self):
        from adoption_study import paired

        def divergent(*args, **kwargs):
            result = paired(*args, **kwargs)
            result["difference"] = {"tick": 8}
            result["matched_ticks"] -= 1
            return result

        with patch("adoption_study.paired", side_effect=divergent):
            result = study(workers=2)
        self.assertNotIn("pattern", result["summary"])
        self.assertTrue(all("report" not in r for r in result["runs"]))

    def test_only_common_completions_support_a_trend(self):
        def report(a, b):
            return {
                "outcomes": [
                    {"id": "a", "saved_ticks": a},
                    {"id": "b", "saved_ticks": b},
                ]
            }

        before = report(0, 0)
        result = trend([before, report(2, -10), report(1, None)])
        self.assertEqual(result["common_completed"], 1)
        self.assertEqual(result["common_saved"], [0, 2, 1])
        self.assertEqual(result["pattern"], "smaller_gain")
        self.assertEqual(
            trend([before, report(None, 2), report(1, None)])["pattern"], "unavailable"
        )
        self.assertEqual(trend([before, before, before])["pattern"], "unchanged")


if __name__ == "__main__":
    unittest.main()
