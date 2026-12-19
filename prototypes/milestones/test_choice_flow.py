"""Physical invariants and matched-policy evidence for the synthetic lane lab."""

import unittest
from itertools import pairwise
from math import hypot

from choice_flow import BRAKE, GAP, LANES, MERGE_END, MODES, Trial


class ChoiceFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = {mode: Trial(42, mode) for mode in MODES}

    def test_matched_demand_and_repeat(self):
        baseline = self.trials["required"].requests
        for mode, trial in self.trials.items():
            self.assertEqual(baseline, trial.requests)
            self.assertEqual(trial.frames, Trial(42, mode).frames)
            self.assertTrue(
                all(o["status"] == "completed" for o in trial.outcomes.values())
            )
            self.assertLess(trial.end, 850)

    def test_real_solo_change_and_effects(self):
        base, solo = self.trials["required"], self.trials["solo"]
        starts = [
            event
            for frame in solo.frames
            for event in frame["events"]
            if event["event"] == "start" and event["reason"] == "optional"
        ]
        self.assertTrue(starts)
        self.assertEqual({event["slot"] for event in starts}, {0})
        self.assertLess(solo.outcomes[0]["travel"], base.outcomes[0]["travel"])
        self.assertNotEqual(
            sum(
                base.outcomes[s]["travel"] - solo.outcomes[s]["travel"]
                for s in range(1, 28)
            ),
            0,
        )

    def test_clearances_and_continuous_budget(self):
        for trial in self.trials.values():
            previous = {}
            for frame in trial.frames:
                vehicles = frame["vehicles"]
                for lane in LANES:
                    ordered = sorted(
                        (v for v in vehicles if lane in v["lanes"]),
                        key=lambda v: v["x"],
                    )
                    for rear, front in pairwise(ordered):
                        self.assertGreaterEqual(
                            front["x"] - front["length"] - rear["x"], GAP - 1e-6
                        )
                for vehicle in vehicles:
                    if 3 in vehicle["lanes"]:
                        self.assertLess(vehicle["x"], MERGE_END)
                    old = previous.get(vehicle["slot"])
                    if old:
                        distance = hypot(
                            vehicle["x"] - old["x"], vehicle["y"] - old["y"]
                        )
                        self.assertLessEqual(distance, vehicle["speed"] + 1e-6)
                        self.assertGreaterEqual(vehicle["x"], old["x"])
                        self.assertLessEqual(
                            old["speed"] - vehicle["speed"], BRAKE + 1e-6
                        )
                        if vehicle["speed"] == 0:
                            self.assertEqual(vehicle["y"], old["y"])
                previous = {v["slot"]: v for v in vehicles}

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            Trial(42, "unsafe")


if __name__ == "__main__":
    unittest.main()
