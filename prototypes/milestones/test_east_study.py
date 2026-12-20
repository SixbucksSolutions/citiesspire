"""Full-resolution crossing evidence and actual-recording replay checks."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from east_study import Study, verify


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study(42)

    def test_full_journeys_and_resolution(self):
        report = self.study.report()
        self.assertTrue(all(report["checks"].values()), report["checks"])
        self.assertEqual(report["checked_frames"], self.study.end + 1)
        self.assertEqual(len(report["trips"]), len(self.study.trial.requests))
        for trip in report["trips"]:
            self.assertEqual(trip["status"], "completed")
            self.assertEqual(trip["segments"], ["approach", "deck", "receiving"])
            self.assertLess(trip["entry_step"], trip["deck_step"])
            self.assertLess(trip["deck_step"], trip["receive_step"])
            self.assertLess(trip["receive_step"], trip["exit_step"])

    def test_detached_samples_and_authoritative_braking(self):
        sample = self.study.sample(self.study.end)
        self.assertNotIn("braking", sample["counts"])
        self.assertIn("brake_events", sample["counts"])
        self.assertTrue(all("brake_events" in row for row in sample["outcomes"]))
        sample["outcomes"][0]["id"] = "changed"
        self.assertNotEqual(self.study.trial.outcomes[0]["id"], "changed")
        for bad in (-1, self.study.end + 1, 1.0, True):
            with self.assertRaises(ValueError):
                self.study.sample(bad)

    def test_identity_and_jump_corruption_detected(self):
        altered = deepcopy(self.study)
        frame = next(f for f in altered.trial.frames if f["vehicles"])
        frame["vehicles"][0]["id"] = "vehicle_wrong"
        self.assertFalse(altered.report()["checks"]["identity_continuity"])
        altered = deepcopy(self.study)
        for frame in altered.trial.frames:
            if frame["step"] > self.study.holds[2] and frame["vehicles"]:
                frame["vehicles"][0]["x"] += 1000
                break
        self.assertFalse(altered.report()["checks"]["no_jumps"])
        altered = deepcopy(self.study)
        for frame in altered.trial.frames:
            if frame["step"] > self.study.holds[2] and frame["vehicles"]:
                frame["vehicles"][0]["y"] += 1000
                break
        self.assertFalse(altered.report()["checks"]["no_jumps"])

    def test_camera_free_canonical_turns(self):
        turns = list(self.study.turns())
        self.assertEqual(turns, list(self.study.turns()))
        self.assertEqual(len(turns), self.study.end + 1)
        final = json.loads(turns[-1])
        self.assertIn("outcomes", final["state"]["sample"])
        self.assertNotIn(b'"braking"', turns[-1])
        self.assertNotIn(b'"camera"', turns[-1])
        self.assertEqual(
            verify(self.study),
            {"passed": True, "matched": len(turns), "total": len(turns)},
        )

    def test_actual_recording_first_difference_and_truncation(self):
        turns = list(self.study.turns())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "recorded.jsonl"
            path.write_bytes(b"".join(turns))
            self.assertTrue(verify(self.study, directory, recorded_path=path)["passed"])
            changed = turns.copy()
            changed[2] = changed[2].replace(b'"step":2', b'"step":999', 1)
            self.assertNotEqual(changed[2], turns[2])
            path.write_bytes(b"".join(changed))
            proof = verify(self.study, directory, recorded_path=path)
            self.assertFalse(proof["passed"])
            self.assertEqual(proof["matched"], 2)
            evidence = Path(proof["difference"]["evidence"])
            self.assertNotEqual(
                (evidence / "reference.jsonl").read_bytes(),
                (evidence / "candidate.jsonl").read_bytes(),
            )
            path.write_bytes(b"".join(turns[:-1]))
            self.assertFalse(
                verify(self.study, directory, recorded_path=path)["passed"]
            )


if __name__ == "__main__":
    unittest.main()
