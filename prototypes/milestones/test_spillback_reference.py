"""Finite receiver safety, release ordering and unchanged through-lane evidence."""

import json
import unittest

from east_study import Study
from spillback_reference import CAPACITY, RELEASE, SpillbackStudy, occupants, reference


class ReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.studies = {mode: SpillbackStudy(mode) for mode in ("open", "held")}

    def test_safe_capacity_and_clean_drain(self):
        for study in self.studies.values():
            self.assertTrue(all(study.report()["checks"].values()))
            self.assertTrue(all(r["used"] <= CAPACITY for r in study.receiver_samples))
            self.assertEqual(study.receiver_samples[-1]["used"], 0)
            self.assertEqual(study.sample(study.end)["counts"]["completed"], 10)
            previous = set()
            for frame, stats in zip(
                study.trial.frames, study.receiver_samples, strict=True
            ):
                current = occupants(frame["vehicles"])
                self.assertEqual(stats["entered"], sorted(current - previous))
                self.assertEqual(stats["cleared"], sorted(previous - current))
                if len(previous) == CAPACITY:
                    self.assertEqual(stats["entered"], [])
                previous = current

    def test_release_keeps_start_step_capacity(self):
        study = self.studies["held"]
        self.assertFalse(study.receiver_samples[RELEASE - 1]["open"])
        released = study.receiver_samples[RELEASE]
        self.assertTrue(released["open"])
        self.assertEqual(released["used"], CAPACITY)
        self.assertEqual(released["entered"], [])
        self.assertGreater(released["deck_queue"], 0)
        self.assertTrue(any(r["leader"] is not None for r in study.receiver_samples))

    def test_through_lane_unchanged(self):
        baseline = Study()
        for study in self.studies.values():
            for frame in baseline.trial.frames:
                expected = [r for r in frame["vehicles"] if r["lane"] == 1]
                actual = [
                    r for r in study.at(frame["step"])["vehicles"] if r["lane"] == 1
                ]
                self.assertEqual(expected, actual)

    def test_receiver_wire_contract(self):
        for mode, study in self.studies.items():
            records = list(reference(mode))
            self.assertEqual(records, list(reference(mode)))
            self.assertTrue(
                all(type(row) is bytes and row.endswith(b"\n") for row in records)
            )
            first = json.loads(records[0])
            self.assertEqual(
                first["state"]["sample"]["receiver"], study.receiver_samples[0]
            )
            self.assertEqual(
                study.setup()["inputs"]["receiver"]["release"], study.release
            )
        with self.assertRaises(ValueError):
            list(reference("invalid"))


if __name__ == "__main__":
    unittest.main()
