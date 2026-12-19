"""Matched-fixture safety, stopped slide, recovery and release checks."""

import unittest
from itertools import pairwise
from math import hypot

import motion_cases as m
from motion import GAP


class MotionCasesTests(unittest.TestCase):
    def test_matched_deterministic_initial_conditions_and_windows(self):
        for case, horizon in m.HORIZONS.items():
            a = m.simulate(case)
            b = m.simulate(case, distance=False)
            self.assertEqual(a, m.simulate(case))
            self.assertEqual(a[0]["vehicles"], b[0]["vehicles"])
            self.assertEqual(len(a), horizon + 1)
            self.assertEqual(len(a), len(b))
            self.assertNotEqual(
                a[0]["vehicles"][0]["id"], m.simulate(case, 43)[0]["vehicles"][0]["id"]
            )

    def test_distance_bounds_and_reservation_gaps(self):
        for case in m.HORIZONS:
            for distance in (True, False):
                frames = m.simulate(case, distance=distance)
                for frame in frames:
                    if frame["gap"] is not None:
                        self.assertGreaterEqual(frame["gap"], GAP)
                    self.assertEqual(
                        frame["queued"], sum(v["speed"] == 0 for v in frame["vehicles"])
                    )
                    for v in frame["vehicles"]:
                        self.assertTrue(set(v["occupied_lanes"]) <= set(v["lanes"]))
                        if 0 < v["progress"] < 1:
                            self.assertEqual(v["lanes"], [1, 2])
                if distance:
                    for before, after in pairwise(frames):
                        old = {v["id"]: v for v in before["vehicles"]}
                        for v in after["vehicles"]:
                            prev = old[v["id"]]
                            self.assertLessEqual(
                                hypot(v["x"] - prev["x"], v["y"] - prev["y"]),
                                v["speed"] + 1e-9,
                            )

    def test_brake_stops_midchange_and_recovers(self):
        distance = m.simulate("brake")
        legacy = m.simulate("brake", distance=False)

        def target(frame):
            return frame["vehicles"][0]

        self.assertEqual([target(f)["speed"] for f in distance[:4]], [9, 6, 3, 0])
        stopped = target(distance[m.STOP_STEP])
        self.assertGreater(stopped["progress"], 0)
        self.assertLess(stopped["progress"], 1)
        for frame in distance[m.STOP_STEP : m.RESUME_STEP]:
            v = target(frame)
            self.assertEqual((v["x"], v["y"]), (stopped["x"], stopped["y"]))
        self.assertNotEqual(target(legacy[2])["y"], target(legacy[3])["y"])
        self.assertEqual(target(legacy[3])["speed"], 0)
        self.assertNotEqual(target(legacy[3])["y"], target(legacy[4])["y"])
        self.assertGreater(
            target(distance[m.RESUME_STEP])["progress"], stopped["progress"]
        )
        self.assertTrue(any("change_complete:0" in f["events"] for f in distance))

    def test_merge_alternates_only_after_previous_tail_clears(self):
        for distance in (True, False):
            frames = m.simulate("merge", distance=distance)
            start, granted = (f["vehicles"][0] for f in frames[:2])
            self.assertEqual(start["x"], granted["x"])
            self.assertEqual(granted["speed"], 0)
            self.assertEqual(
                start["y"] - granted["y"], 0 if distance else m.LANE_WIDTH / 4
            )
            grants = [
                event
                for frame in frames
                for event in frame["events"]
                if event.startswith("grant:")
            ]
            self.assertEqual(grants, ["grant:0", "grant:1", "grant:2", "grant:3"])
            previous = None
            for frame in frames:
                for event in frame["events"]:
                    if event.startswith("grant:"):
                        if previous is not None:
                            self.assertIn(f"clear:{previous}", frame["events"])
                        previous = int(event.split(":")[1])
            self.assertEqual(frames[-1]["vehicles"], [])


if __name__ == "__main__":
    unittest.main()
