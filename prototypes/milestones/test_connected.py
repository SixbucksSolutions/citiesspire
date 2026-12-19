"""Feed timing changes advice while retaining matched physical replay inputs."""

import unittest
from unittest.mock import patch

from adoption import AdoptionFlow
from adoption_study import _run
from connected import REPORT_TICKS, _inputs, compare_feeds


class FeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {
            percent: compare_feeds(percent=percent, workers=2)
            for percent in (0, 30, 100)
        }

    def test_matched_inputs_cohorts_and_delivery_windows(self):
        for percent, result in self.results.items():
            self.assertEqual(
                result["summary"], {"matched_ticks": 120, "total_ticks": 120}
            )
            ids = []
            for feed, tick in REPORT_TICKS.items():
                row = result[feed]
                self.assertEqual((row["report_tick"], row["delay"]), (tick, tick - 12))
                self.assertEqual(row["eligible"], 90)
                self.assertIsNone(row["replay"]["difference"])
                decisions = row["decisions"]
                ids.append({i for i, d in decisions.items() if d["guided"]})
                for decision in decisions.values():
                    self.assertEqual(
                        decision["warned"],
                        decision["guided"] and tick < decision["tick"] <= 36,
                    )
                    self.assertEqual(
                        decision["route"],
                        "surface" if decision["warned"] else decision["original"],
                    )
            self.assertEqual(ids[0], ids[1])
            self.assertEqual(len(ids[0]), 90 * percent // 100)
            crowd, city = (_inputs(42, f).commands for f in ("crowd", "city"))
            self.assertEqual(
                [c for c in crowd if c[1] != "warn"],
                [c for c in city if c[1] != "warn"],
            )

    def test_benefit_zero_and_harm_are_reported(self):
        savings = {
            p: r["report"]["groups"]["total"]["net_saved"]
            for p, r in self.results.items()
        }
        self.assertEqual(savings[0], 0)
        self.assertGreater(savings[30], 0)
        self.assertLess(savings[100], 0)
        self.assertTrue(self.results[30]["report"]["unfinished"])

    def test_divergent_replay_suppresses_report_and_trace_is_feed_only(self):
        class Trace:
            def __init__(self):
                self.events = []

            def emit(self, event, tick, **fields):
                self.events.append((event, tick, fields))

        def divergent(*args, **kwargs):
            row, records = _run(*args, **kwargs)
            row["replay"]["difference"] = {"tick": 1}
            row["replay"]["matched_ticks"] = 59
            return row, records

        trace = Trace()
        with patch("connected._run", side_effect=divergent):
            result = compare_feeds(workers=2, trace=trace)
        self.assertIsNone(result["report"])
        self.assertEqual(result["summary"]["matched_ticks"], 118)
        self.assertEqual(len(trace.events), 120)
        self.assertEqual({e[0] for e in trace.events}, {"feed_tick"})
        self.assertEqual({e[2]["feed"] for e in trace.events}, {"crowd", "city"})

    def test_invalid_inputs_and_legacy_default(self):
        for fields in (
            {"seed": True},
            {"seed": "42"},
            {"percent": True},
            {"percent": 50},
            {"workers": True},
            {"workers": 1},
            {"workers": 2.5},
            {"workers": 65},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                compare_feeds(**fields)  # pyright: ignore[reportArgumentType] - intentional runtime validation
        self.assertEqual(AdoptionFlow().report_after, 28)
        for report_after in (12, 36, True, 16.0):
            with self.assertRaises(ValueError):
                AdoptionFlow(report_after=report_after)  # pyright: ignore[reportArgumentType] - intentional runtime validation


if __name__ == "__main__":
    unittest.main()
