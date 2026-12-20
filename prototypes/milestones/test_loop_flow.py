"""Physical invariants for the queued merge shared-loop experiment."""

import unittest
from itertools import pairwise
from math import hypot

from choice_flow import BRAKE, CHANGE, MERGE_END, PythonLookup
from loop_flow import GAP, LENGTH, OPEN_STEP, STOP_X, Trial


class LoopFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trial = Trial(PythonLookup())

    def test_lookup_repeat_and_discharge(self):
        trial = self.trial
        self.assertEqual(trial.frames, Trial(None).frames)
        self.assertEqual(trial.frames, Trial(PythonLookup()).frames)
        self.assertLess(trial.end, trial.max_steps - 1)
        self.assertTrue(
            all(o["status"] == "completed" for o in trial.outcomes.values())
        )
        self.assertEqual(trial.frames[-1]["completed_slots"], list(range(5)))
        self.assertGreater(max(f["counts"]["offmap"] for f in trial.frames), 0)
        self.assertEqual(len({r["id"] for r in trial.requests}), 5)

    def test_observable_holds(self):
        t = self.trial
        h = t.holds
        self.assertLess(h["reserve"], h["queue"])
        self.assertLess(h["queue"], h["release"])
        self.assertLess(h["release"], h["exit"])
        self.assertLessEqual(h["exit"], h["final"])
        q = t.at(h["queue"])
        self.assertEqual(sum(v["stopped"] for v in q["vehicles"]), len(t.requests))
        car = next(v for v in q["vehicles"] if v["slot"] == 0)
        self.assertEqual(car["lanes"], [3, 2])
        self.assertTrue(all(o["braking"] and o["waiting"] for o in t.outcomes.values()))
        start = next(v for v in t.at(h["reserve"])["vehicles"] if v["slot"] == 0)
        finish = next(v for v in t.at(h["release"])["vehicles"] if v["slot"] == 0)
        # Start event precedes that substep's bounded movement.
        self.assertGreaterEqual(
            finish["x"] - finish["length"], start["x"] - start["speed"] + CHANGE
        )
        self.assertLess(finish["x"], MERGE_END)
        self.assertLess(MERGE_END, LENGTH)

    def test_motion_gaps_stop_and_rear_exit(self):
        previous = {}
        for f in self.trial.frames:
            vehicles = f["vehicles"]
            for lane in (2, 3):
                ordered = sorted(
                    (v for v in vehicles if lane in v["lanes"]), key=lambda v: v["x"]
                )
                for rear, front in pairwise(ordered):
                    self.assertGreaterEqual(
                        front["x"] - front["length"] - rear["x"], GAP - 1e-6
                    )
            for v in vehicles:
                if f["step"] < OPEN_STEP:
                    self.assertLessEqual(v["x"], STOP_X + 1e-6)
                old = previous.get(v["slot"])
                if old:
                    self.assertGreaterEqual(v["x"], old["x"])
                    self.assertLessEqual(
                        hypot(v["x"] - old["x"], v["y"] - old["y"]), v["speed"] + 1e-6
                    )
                    self.assertLessEqual(old["speed"] - v["speed"], BRAKE + 1e-6)
                    if v["stopped"]:
                        self.assertEqual(v["y"], old["y"])
            for e in f["events"]:
                if e["event"] == "complete":
                    old = previous[e["slot"]]
                    self.assertGreaterEqual(old["x"] + 3.5 - old["length"], LENGTH)
            self.assertEqual(len(f["offmap_slots"]), f["counts"]["offmap"])
            previous = {v["slot"]: v for v in vehicles}


if __name__ == "__main__":
    unittest.main()
