"""Passing opt-in retains the accepted loop contract and physical bounds."""

import hashlib
import unittest
from collections import Counter

from choice_flow import CHANGE, PythonLookup
from loop_flow import LENGTH, OPEN_STEP, Trial
from loop_study import Run


class PassingFlowTests(unittest.TestCase):
    def test_default_frozen_turns(self):
        run = Run(PythonLookup())
        self.assertEqual(
            hashlib.sha256(b"".join(run.turns())).hexdigest(),
            "38fa6b2cd2522522b41fb564d9f8a91e95306faca1bf1a67a82de7bfb75562ea",
        )
        self.assertEqual(
            list(run.turns()), list(Run(PythonLookup(), allow_pass=None).turns())
        )

    def test_matched_policy_and_setup(self):
        off = Run(PythonLookup(), allow_pass=False)
        on = Run(PythonLookup(), allow_pass=True)
        self.assertEqual(off.trial.requests, on.trial.requests)
        for run, enabled in ((off, False), (on, True)):
            setup = run.setup()
            self.assertEqual(setup["scenario"], "passing_lane")
            self.assertIs(setup["inputs"]["allow_pass"], enabled)
            self.assertEqual(setup["inputs"]["optional_horizon"], LENGTH)
            self.assertEqual(
                [lane["lane"] for lane in setup["layout"]["lanes"]], [1, 2, 3]
            )
            self.assertEqual(run.report()["completed"], 5)
            self.assertEqual(
                list(run.turns()), list(Run(PythonLookup(), allow_pass=enabled).turns())
            )
            for frame in run.trial.frames[:OPEN_STEP]:
                self.assertTrue(
                    all(v["x"] <= setup["layout"]["stop_x"] for v in frame["vehicles"])
                )
        self.assertEqual(off.trial.frames[-1]["counts"]["optional"], 0)
        optional = [
            (frame, event)
            for frame in on.trial.frames
            for event in frame["events"]
            if event["event"] == "start" and event["reason"] == "optional"
        ]
        self.assertTrue(optional)
        for frame, event in optional:
            self.assertEqual(event["slot"], 0)
            self.assertEqual((event["source"], event["target"]), (2, 1))
            # Decision precedes movement, so use the previous committed front.
            previous = on.trial.frames[frame["step"] - 1]
            car = next(v for v in previous["vehicles"] if v["slot"] == 0)
            self.assertLess(car["x"] + CHANGE + car["length"], LENGTH)

    def test_brake_starts_are_individual_events(self):
        for enabled in (False, True):
            run = Run(PythonLookup(), allow_pass=enabled)
            starts = Counter()
            for frame in run.trial.frames:
                for event in frame["events"]:
                    if event["event"] == "brake":
                        starts[event["slot"]] += 1
                self.assertEqual(sum(starts.values()), frame["counts"]["braking"])
            self.assertEqual(
                dict(starts),
                {slot: out["braking"] for slot, out in run.trial.outcomes.items()},
            )
            self.assertTrue(
                all(
                    out["required"] == (slot == 0)
                    for slot, out in run.trial.outcomes.items()
                )
            )

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            Trial(None, allow_pass=1)  # pyright: ignore[reportArgumentType]


if __name__ == "__main__":
    unittest.main()
