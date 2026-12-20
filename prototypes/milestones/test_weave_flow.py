"""Physical and replay checks for the synthetic exit weave."""

import unittest
from math import hypot

from choice_flow import BRAKE
from weave_flow import FORK, GAP, MERGE_END, Trial


class WeaveTests(unittest.TestCase):
    def test_matched_replay_and_results(self):
        opened, closed = Trial("open"), Trial("closed")
        self.assertEqual(opened.frames, Trial("open").frames)
        self.assertEqual(closed.frames, Trial("closed").frames)
        self.assertEqual(
            [r["id"] for r in opened.requests], [r["id"] for r in closed.requests]
        )
        self.assertEqual(opened.requests[:2], closed.requests[:2])
        for key in opened.requests[2]:
            if key not in ("arrival", "created_tick", "created_substep"):
                self.assertEqual(opened.requests[2][key], closed.requests[2][key])
        self.assertEqual(opened.outcomes[0]["route_result"], "exit")
        self.assertEqual(closed.outcomes[0]["status"], "missed")
        self.assertEqual(opened.holds[0]["step"], closed.holds[0]["step"])
        self.assertTrue(opened.holds[0]["safe"])
        self.assertLess(closed.holds[0]["front_gap"], closed.holds[0]["front_required"])
        self.assertGreater(closed.outcomes[0]["braking"], 0)
        self.assertLess(closed.holds[0]["following_gap"], 20)

    def test_motion_reservations_and_rear_clearance(self):
        for mode in ("open", "closed"):
            trial = Trial(mode)
            previous = {}
            for frame in trial.frames:
                rows = frame["vehicles"]
                for row in rows:
                    old = previous.get(row["slot"])
                    if old:
                        self.assertGreaterEqual(row["x"], old["x"])
                        self.assertLessEqual(
                            hypot(row["x"] - old["x"], row["y"] - old["y"]),
                            row["speed"] + 0.001,
                        )
                        self.assertGreaterEqual(
                            row["speed"] - old["speed"], -BRAKE - 0.001
                        )
                    for other in rows:
                        if (
                            row["slot"] != other["slot"]
                            and set(row["lanes"]) & set(other["lanes"])
                            and row["x"] >= other["x"]
                        ):
                            self.assertGreaterEqual(
                                row["x"] - row["length"] - other["x"], GAP - 0.001
                            )
                for event in frame["events"]:
                    if event["event"] == "start" and event["slot"] == 0:
                        self.assertGreaterEqual(previous[0]["x"], MERGE_END)
                    if event["event"] == "finish" and event["slot"] == 0:
                        row = next(r for r in rows if r["slot"] == 0)
                        self.assertLess(row["x"], FORK)
                previous = {row["slot"]: row for row in rows}
            self.assertFalse(trial.frames[-1]["vehicles"])
            self.assertTrue(
                all(out["status"] != "unfinished" for out in trial.outcomes.values())
            )
            self.assertTrue(
                any(
                    e["event"] == "finish" and e["slot"] == 2
                    for f in trial.frames
                    for e in f["events"]
                )
            )
