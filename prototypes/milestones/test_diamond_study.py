"""Matched cohorts, legal route previews and canonical diamond replay."""

import json
import tempfile
import unittest
from pathlib import Path

from diamond_network import MOVEMENTS
from diamond_study import Study, verify


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study(42)

    def test_twelve_movements_and_missing_access(self):
        study = self.study
        self.assertEqual(len(study.report()["movements"]), 12)
        for origin, destination in MOVEMENTS:
            for name, row in study.movement(origin, destination).items():
                trial = getattr(study, name)
                self.assertEqual(
                    row["requested"],
                    row["completed"] + row["unfinished"] + row["unserved"],
                )
                if row["path"]:
                    self.assertTrue(trial.network.legal(tuple(row["path"])))
        north = study.movement("W", "N")
        south = study.movement("W", "S")
        self.assertIn("eb_off", north["base"]["path"])
        self.assertIn("next_exit", north["arm"]["path"])
        self.assertEqual(south["arm"]["path"], [])
        self.assertEqual(south["arm"]["requested"], south["arm"]["unserved"])
        self.assertIsNone(south["arm"]["mean"])

    def test_common_completed_cohort_only(self):
        study = self.study
        common = {
            slot
            for slot, outcome in study.base.outcomes.items()
            if outcome["status"] == study.arm.outcomes[slot]["status"] == "completed"
        }
        matched = study.report()["matched"]
        self.assertEqual(matched["count"], len(common))
        self.assertEqual(
            matched["net_time"],
            sum(
                study.arm.outcomes[s]["travel"] - study.base.outcomes[s]["travel"]
                for s in common
            ),
        )
        self.assertGreater(study.report()["arm"]["unserved"], 0)

    def test_guided_checkpoints_and_final_outcomes(self):
        study = self.study
        self.assertTrue(0 < study.fork < study.peak < study.end)
        approach = study.arm.outcomes[0]["planned"][0]
        probe = next(v for v in study.arm.at(study.fork)["vehicles"] if v["slot"] == 0)
        self.assertEqual(probe["link"], approach)
        self.assertFalse(probe["crossing"])
        final = study.sample(study.end)
        for name in ("base", "arm"):
            self.assertEqual(len(final[name]["outcomes"]), len(study.base.requests))
        final["arm"]["outcomes"][0]["path"].clear()
        self.assertTrue(study.arm.outcomes[0]["path"])

    def test_canonical_turns_and_replay(self):
        study = self.study
        turns = list(study.turns())
        self.assertEqual(len(turns), study.end + 1)
        self.assertTrue(all(t.endswith(b"\n") for t in turns))
        self.assertEqual(turns, list(study.turns()))
        last = json.loads(turns[-1])
        self.assertIn("outcomes", last["state"]["sample"]["arm"])
        self.assertEqual(
            verify(study), {"passed": True, "matched": len(turns), "total": len(turns)}
        )

    def test_first_mismatch_preserved(self):
        study = Study(42)
        study.arm.outcomes[0]["wait"] += 1
        with tempfile.TemporaryDirectory() as directory:
            proof = verify(study, directory)
            self.assertFalse(proof["passed"])
            self.assertEqual(proof["matched"], study.end)
            folder = Path(proof["difference"]["evidence"])
            self.assertNotEqual(
                (folder / "reference.jsonl").read_bytes(),
                (folder / "candidate.jsonl").read_bytes(),
            )

    def test_rejects_invalid_queries(self):
        with self.assertRaises(ValueError):
            self.study.movement("W", "W")
        with self.assertRaises(ValueError):
            self.study.sample(-1)


if __name__ == "__main__":
    unittest.main()
