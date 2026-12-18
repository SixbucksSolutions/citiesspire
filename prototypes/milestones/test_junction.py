"""Safety and matched-demand checks for the fixed-step junction experiment."""

import unittest
from itertools import pairwise
from math import hypot

import junction as j
from motion import PROFILES


class JunctionTests(unittest.TestCase):
    def test_every_motion_step_fits_the_vehicle_speed(self):
        for early in (True, False):
            for blocked in (True, False):
                frames = j.simulate(early=early, blocked=blocked)
                changes = 0
                for before, after in pairwise(frames):
                    previous = {car["id"]: car for car in before["vehicles"]}
                    for car in after["vehicles"]:
                        old = previous[car["id"]]
                        dx = car["x"] - old["x"]
                        dy = car["y"] - old["y"]
                        self.assertLessEqual(
                            car["speed"], PROFILES[car["kind"]].top_speed
                        )
                        self.assertLessEqual(
                            hypot(dx, dy), car["speed"] / j.STEPS + 1e-9
                        )
                        if car["slot"] == 0 and car["x"] < j.CUTOFF_X and dy:
                            changes += 1
                            self.assertGreater(dx, 0)
                            self.assertLess(dy, 0)
                self.assertEqual(changes > 0, early)

    def test_stopped_mid_change_stays_put(self):
        driver = j.demand(42)[0]
        driver.lane = "left"
        driver.change_start = driver.s
        driver.s += j.LANE_CHANGE_DISTANCE / 2
        driver.speed = 0
        before = j.pose(driver)
        self.assertEqual(before[1], (j.LEFT_Y + j.THROUGH_Y) / 2)
        for _ in range(2 * j.STEPS):
            driver.s += j.forward_distance(driver, driver.speed / j.STEPS)
            self.assertEqual(j.pose(driver), before)

    def test_determinism_and_matched_inputs(self):
        self.assertEqual(j.simulate(), j.simulate())
        early = j.simulate()
        late = j.simulate(early=False)
        self.assertEqual(early[0]["vehicles"], late[0]["vehicles"])
        self.assertNotEqual(j.demand(42)[0].trip.id, j.demand(43)[0].trip.id)
        self.assertEqual(len(early), j.TICKS * j.STEPS + 1)
        for frame in early + late:
            self.assertEqual(
                frame["completed"] + frame["unfinished"], len(j.demand(42))
            )

    def test_guidance_and_legal_fallback(self):
        early = j.simulate()
        late = j.simulate(early=False)
        self.assertTrue(any("target_lane_change" in f["events"] for f in early))
        self.assertTrue(any("target_cross" in f["events"] for f in early))
        self.assertEqual(early[-1]["missed"], 0)
        self.assertEqual(late[-1]["missed"], 1)
        self.assertFalse(any("target_cross" in f["events"] for f in late))
        for f in late:
            for v in f["vehicles"]:
                if v["slot"] == 0:
                    self.assertEqual(v["y"], j.THROUGH_Y)
        advice = late[j.LATE_GUIDANCE * j.STEPS]["vehicles"][0]
        self.assertLess(advice["x"], j.CUTOFF_X)
        self.assertLess(advice["x"], j.STOP_X)

    def test_blockage_release_and_waiting(self):
        held = j.simulate()
        opened = j.simulate(blocked=False)
        self.assertTrue(any("leader_box_wait" in f["events"] for f in held))
        self.assertTrue(any("leader_yield" in f["events"] for f in opened))
        self.assertGreater(held[-1]["waiting"], opened[-1]["waiting"])
        cross = next(f for f in held if "target_cross" in f["events"])
        self.assertGreaterEqual(cross["tick"], j.RELEASE_TICK)
        forever = j.simulate(release_tick=j.TICKS + 1)
        self.assertFalse(any("target_cross" in f["events"] for f in forever))
        self.assertTrue(
            all(
                v["x"] <= j.STOP_X
                for f in forever
                for v in f["vehicles"]
                if v["slot"] in (0, 1, 5)
            )
        )

    def test_priority_car_clears_without_braking_after_conflict(self):
        for blocked in (True, False):
            frames = j.simulate(blocked=blocked)
            samples = [v for f in frames for v in f["vehicles"] if v["slot"] == 2]
            cleared = [v for v in samples if v["x"] < 250]
            self.assertTrue(cleared)
            self.assertTrue(
                all(v["speed"] == PROFILES["car"].top_speed for v in cleared)
            )
            self.assertFalse(any(v["slot"] == 2 for v in frames[-1]["vehicles"]))
            actual_yields = [
                f
                for f in frames
                if "leader_yield" in f["events"]
                and any(v["slot"] == 1 and v["speed"] == 0 for v in f["vehicles"])
            ]
            self.assertTrue(actual_yields)
            self.assertFalse(any("target_yield" in f["events"] for f in frames))
            self.assertTrue(any("target_queue_wait" in f["events"] for f in frames))

    def test_completion_and_integer_wait_accounting(self):
        frames = j.simulate()
        self.assertTrue(any("target_completed" in f["events"] for f in frames))
        final_target = [v for f in frames for v in f["vehicles"] if v["slot"] == 0][-1]
        self.assertLess(final_target["y"], 0)
        self.assertGreaterEqual(final_target["y"] + PROFILES["car"].length / 2, 0)
        stopped = 0
        for f in frames[1:]:
            stopped += sum(v["speed"] < 0.05 for v in f["vehicles"])
            self.assertEqual(f["waiting"], stopped / j.STEPS)
        self.assertTrue(any("target_lane_ready" in f["events"] for f in frames))

    def test_substep_conflicts_and_following_clearance(self):
        for early in (True, False):
            for blocked in (True, False):
                frames = j.simulate(early=early, blocked=blocked)
                for f in frames:
                    cars = f["vehicles"]
                    # Every axis-aligned lane keeps real body clearance.
                    for index, a in enumerate(cars):
                        for b in cars[index + 1 :]:
                            length = (
                                PROFILES[a["kind"]].length + PROFILES[b["kind"]].length
                            ) / 2
                            if a["angle"] == b["angle"] == 0 and a["y"] == b["y"]:
                                self.assertGreaterEqual(
                                    abs(a["x"] - b["x"]), length + j.GAP - 1e-7
                                )
                            if a["angle"] == b["angle"] == 270 and a["x"] == b["x"]:
                                self.assertGreaterEqual(
                                    abs(a["y"] - b["y"]), length + j.GAP - 1e-7
                                )
                    turning = [
                        v
                        for v in cars
                        if v["slot"] in (0, 1, 5)
                        and v["x"] > 300
                        and v["y"] > 136
                        and v["y"] < 200
                    ]
                    oncoming = [
                        v for v in cars if v["slot"] == 2 and 270 < v["x"] < 370
                    ]
                    self.assertFalse(turning and oncoming)


if __name__ == "__main__":
    unittest.main()
