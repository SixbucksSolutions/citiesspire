"""Matched lane-policy cohorts and deterministic committed replay."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from choice_flow import MODES
from choice_study import Study, verify


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study(42)

    def test_matched_inputs_and_causal_labels(self):
        study = self.study
        for trial in study.trials.values():
            self.assertEqual(trial.requests, study.trials["required"].requests)
        self.assertEqual(
            study.comparison("solo")["interpretation"], "single-driver intervention"
        )
        for mode in ("mixed", "all"):
            self.assertEqual(
                study.comparison(mode)["interpretation"], "fleet policy comparison"
            )
        self.assertEqual(study.comparison("required")["net_saved"], 0)

    def test_common_completed_only_with_explicit_unfinished(self):
        study = deepcopy(self.study)
        base = study.trials["required"].outcomes
        arm = study.trials["solo"].outcomes
        arm[0]["status"], arm[0]["travel"] = "unfinished", None
        result = study.comparison("solo")
        common = [
            s for s in base if base[s]["status"] == arm[s]["status"] == "completed"
        ]
        self.assertEqual(result["paired"], len(common))
        self.assertIsNone(result["focus_saved"])
        self.assertGreaterEqual(result["unfinished"], 1)
        self.assertEqual(result["base_time"], sum(base[s]["travel"] for s in common))
        self.assertEqual(result["current_time"], sum(arm[s]["travel"] for s in common))
        self.assertEqual(
            result["net_saved"], result["base_time"] - result["current_time"]
        )
        self.assertEqual(result["others_saved"], result["net_saved"])

    def test_largest_delay_is_a_matched_trip_with_stable_tie_break(self):
        study = deepcopy(self.study)
        self.assertIsNone(study.comparison("required")["loss_slot"])
        edited = study.trials["solo"].outcomes
        for slot in (6, 2):
            edited[slot]["travel"] = (
                study.trials["required"].outcomes[slot]["travel"] + 500
            )
        result = study.comparison("solo")
        self.assertEqual((result["loss_slot"], result["largest_loss"]), (2, 500))
        edited[2].update(status="unfinished", travel=None)
        self.assertEqual(study.comparison("solo")["loss_slot"], 6)

    def test_guidance_and_final_summary_are_detached(self):
        study = self.study
        self.assertLess(study.start, study.middle)
        self.assertLess(study.middle, study.finish)
        self.assertLess(study.finish, study.end)
        vehicle = next(
            v for v in study.at("solo", study.middle)["vehicles"] if v["slot"] == 0
        )
        self.assertEqual(len(vehicle["lanes"]), 2)
        final = study.sample(study.end)
        self.assertEqual(final["summary"], study.report())
        for mode in MODES:
            self.assertEqual(
                len(final[mode]["outcomes"]), len(study.trials[mode].requests)
            )
        final["solo"]["outcomes"][0]["travel"] = -999
        self.assertNotEqual(study.trials["solo"].outcomes[0]["travel"], -999)
        with self.assertRaises(ValueError):
            study.sample(-1)

    def test_reject_mismatched_profiles(self):
        from choice_study import Trial

        def changed(seed, mode):
            trial = Trial(seed, mode)
            if mode == "all":
                trial.requests[0]["profile"]["patience"] += 1
            return trial

        with (
            patch("choice_study.Trial", side_effect=changed),
            self.assertRaises(ValueError),
        ):
            Study(42)

    def test_canonical_turns_and_fresh_replay(self):
        turns = list(self.study.turns())
        self.assertEqual(len(turns), self.study.end + 1)
        self.assertEqual(turns, list(self.study.turns()))
        self.assertTrue(all(row.endswith(b"\n") for row in turns))
        last = json.loads(turns[-1])
        self.assertIn("outcomes", last["state"]["sample"]["solo"])
        self.assertEqual(
            verify(self.study),
            {"passed": True, "matched": len(turns), "total": len(turns)},
        )

    def test_first_difference_retained(self):
        study = deepcopy(self.study)
        study.trials["solo"].frames[1]["counts"]["waiting"] += 1
        with tempfile.TemporaryDirectory() as directory:
            proof = verify(study, directory)
            self.assertFalse(proof["passed"])
            self.assertEqual(proof["matched"], 1)
            folder = Path(proof["difference"]["evidence"])
            self.assertNotEqual(
                (folder / "reference.jsonl").read_bytes(),
                (folder / "candidate.jsonl").read_bytes(),
            )


if __name__ == "__main__":
    unittest.main()
