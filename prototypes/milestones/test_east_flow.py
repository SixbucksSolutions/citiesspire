"""Whole-trip safety, identity and continuous corridor regression checks."""

import unittest
from math import hypot

from choice_flow import ACCEL, GAP
from east_flow import DECK_END, DECK_START, LENGTH, Trial
from sim_identity import json_bytes, parse_id


class EastFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trial = Trial()

    def test_whole_trip_motion_and_clearances(self):
        previous = {}
        for frame in self.trial.frames:
            cars = frame["vehicles"]
            for row in cars:
                old = previous.get(row["slot"])
                if old:
                    self.assertGreaterEqual(row["x"], old["x"])
                    self.assertLessEqual(
                        hypot(row["x"] - old["x"], row["y"] - old["y"]),
                        row["speed"] + 0.000002,
                    )
                    self.assertLessEqual(row["speed"] - old["speed"], ACCEL + 0.000002)
                    self.assertEqual(row["id"], old["id"])
                for other in cars:
                    if (
                        other["slot"] != row["slot"]
                        and other["x"] >= row["x"]
                        and set(row["lanes"]) & set(other["lanes"])
                    ):
                        self.assertGreaterEqual(
                            other["x"] - other["length"] - row["x"], GAP - 0.000002
                        )
                previous[row["slot"]] = row
        for slot, out in self.trial.outcomes.items():
            self.assertEqual(out["status"], "completed")
            self.assertGreaterEqual(
                previous[slot]["x"] + 3.5 - previous[slot]["length"], LENGTH
            )
            self.assertLess(out["entry_step"], out["deck_step"])
            self.assertLess(out["deck_step"], out["receive_step"])
            self.assertLess(out["receive_step"], out["exit_step"])

    def test_focus_story_and_seam_occupancy(self):
        trial = self.trial
        self.assertLess(trial.yield_step, trial.merge_step)
        self.assertLess(trial.merge_step, trial.deck_step)
        self.assertLess(trial.deck_step, trial.receive_step)
        car = next(r for r in trial.at(trial.merge_step)["vehicles"] if r["slot"] == 0)
        self.assertEqual(car["lanes"], [3, 2])
        for slot in (0, 1):
            rows = [
                r for r in trial.at(trial.deck_step)["vehicles"] if r["slot"] == slot
            ]
            self.assertEqual(len(rows), 1)
            self.assertTrue(DECK_START < rows[0]["x"] < DECK_END)
            self.assertTrue(
                any(
                    len(r["segments"]) == 2
                    for f in trial.frames
                    for r in f["vehicles"]
                    if r["slot"] == slot
                )
            )
        self.assertEqual(trial.at(trial.end)["counts"]["completed"], 10)

    def test_repeat_and_typed_geometry(self):
        self.assertEqual(json_bytes(self.trial.frames), json_bytes(Trial().frames))
        for segment in self.trial.layout()["segments"]:
            parse_id(segment["id"], "segment")
            for lane in segment["lanes"]:
                parse_id(lane["id"], "lane")
        for request in self.trial.requests:
            parse_id(request["id"], "vehicle")
            self.assertEqual(
                request["arrival"],
                request["created_tick"] * 12 + request["created_substep"],
            )


if __name__ == "__main__":
    unittest.main()
