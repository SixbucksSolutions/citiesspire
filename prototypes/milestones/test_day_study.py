"""Full demand, cutoffs, replay and exact queue accounting for the workday."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import day_study as study
from day_demand import AADT, DAY, DIRECTIONS, TRUCK_AADT, DemandSample
from day_flow import FREE_SECONDS, Journey
from day_playback import records
from sim_identity import parse_id


class AccountingTest(unittest.TestCase):
    def test_sample_and_cohort_boundaries(self):
        # Deliberately queue at every stage. At release, a trip leaves its queue.
        a = DemandSample(0, 4 * 3600, False)
        b = DemandSample(1, 10 * 3600, False)
        c = DemandSample(2, 13 * 3600, True)
        d = DemandSample(3, 19 * 3600, False)
        requests = [a, b, c, d]
        journeys = [
            Journey(a, 1, 15300, 16200, 17100, 18000),
            Journey(b, 1, 36100, 36500, 37000, 38000),
            Journey(c, 1, 48000, 49000, 50000, DAY),
            Journey(d, 1, 69000, 70000, 71000, DAY + 1),
        ]
        with patch.object(study, "simulate", return_value=iter(journeys)):
            r = study._summarize(requests, "west", 1)
        self.assertEqual([r.groups[p].count for p in ("am", "pm", "day")], [1, 1, 4])
        self.assertEqual(r.groups["day"].by_midnight, 3)
        self.assertEqual(r.groups["pm"].by_midnight, 1)
        self.assertEqual(r.groups["am"].outside, 900)
        self.assertEqual(r.frames[16].outside, 1)
        self.assertEqual(r.frames[17].outside, 0)
        self.assertEqual(r.frames[18].before, 0)
        self.assertEqual(r.frames[19].after, 0)
        self.assertEqual(r.frames[20].completed, 1)
        self.assertEqual(r.report()["unfinished_at_midnight"], 1)
        self.assertEqual(r.report()["drain_s"], 1)

    def test_ledger_names_entities_and_keeps_id_on_upgrade(self):
        request = DemandSample(10, 120, True)
        with (
            TemporaryDirectory() as folder,
            patch.object(study, "demand", return_value=[request]),
        ):
            path = Path(folder) / "trips.jsonl"
            study.write_trips(path, 42, "west", 1)
            row = json.loads(path.read_text())
            self.assertEqual(row["created_tick"], 120)
            parse_id(row["id"], "vehicle")
            parse_id(row["lane_id"], "lane")
            with self.assertRaises(FileExistsError):
                study.write_trips(path, 42, "west", 2)
            other = Path(folder) / "other.jsonl"
            study.write_trips(other, 42, "west", 4)
            self.assertEqual(row["id"], json.loads(other.read_text())["id"])


class WorkdayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = study.Study(42)

    def test_every_vehicle_and_second_accounted_for(self):
        for direction in DIRECTIONS:
            for n in study.WIDTHS:
                result = self.s.cases[direction, n]
                for m in result.groups.values():
                    self.assertGreater(m.count, 0)
                    self.assertEqual(
                        m.travel, FREE_SECONDS * m.count + m.before + m.after
                    )
                    self.assertLessEqual(m.outside, m.before)
                day = result.groups["day"]
                self.assertEqual(
                    result.frames[study.MIDNIGHT].completed, day.by_midnight
                )
                self.assertEqual(result.frames[-1].completed, day.count)
                for f in result.frames:
                    self.assertLessEqual(f.outside, f.before)
                    self.assertLessEqual(f.before + f.after, f.outside + f.on_road)
                    if f.second >= DAY:
                        self.assertEqual(f.completed + f.on_road + f.outside, day.count)

    def test_matched_splits_and_measured_savings(self):
        for w, e in study.SPLITS:
            a, b = self.s.pair(w, e)
            combined = self.s.combined(w, e)
            self.assertEqual(combined["requested"], AADT)
            self.assertEqual(a.trucks + b.trucks, TRUCK_AADT)
            self.assertEqual(
                combined["travel_s"], a.groups["day"].travel + b.groups["day"].travel
            )
            self.assertEqual(combined["last_exit_s"], max(a.finish, b.finish))
        self.assertEqual(self.s.combined(1, 1)["unfinished_at_midnight"], 151927)
        self.assertEqual(self.s.combined(4, 4)["unfinished_at_midnight"], 758)
        self.assertIsNone(study.marginal(self.s.cases, "west", "am", 1))
        west = study.marginal(self.s.cases, "west", "am", 5)
        east = study.marginal(self.s.cases, "east", "pm", 5)
        if west is None or east is None:
            self.fail("Missing fifth-lane comparisons")
        self.assertLess(abs(west), 1)
        self.assertAlmostEqual(east, 587.177, places=3)
        self.assertGreater(
            self.s.cases["west", 5].groups["am"].after,
            self.s.cases["west", 4].groups["am"].after,
        )

    def test_independent_replay_and_first_difference(self):
        with TemporaryDirectory() as folder:
            proof = study.verify(self.s, folder)
            self.assertTrue(proof["passed"])
            self.assertEqual(proof["matched"], self.s.end + 1)
            fresh = next(records(self.s))
            with (
                patch.object(study, "Study", return_value=self.s),
                patch(
                    "day_playback.records", side_effect=[iter([fresh]), iter([b"{}"])]
                ),
            ):
                failed = study.verify(self.s, folder)
            self.assertFalse(failed["passed"])
            self.assertEqual(failed["matched"], 0)
            saved = Path(failed["difference"]["evidence"])
            self.assertEqual((saved / "reference.jsonl").read_bytes(), fresh)
            self.assertEqual((saved / "candidate.jsonl").read_bytes(), b"{}")
