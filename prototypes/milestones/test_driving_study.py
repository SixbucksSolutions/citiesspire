"""Reproducible driving comparisons and independently checked measurements."""

import copy
import unittest
from itertools import pairwise
from math import hypot
from unittest.mock import patch

import driving_study as study
import first_flow
import lane_flow
import motion_cases as motion


class DrivingStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.comparisons = {key: study.compare(key, repeats=2) for key in study.CASES}

    def test_matched_demand_horizons_and_repeated_snapshots(self):
        for key, comparison in self.comparisons.items():
            with self.subTest(case=key):
                self.assertEqual(comparison.seed, 42)
                self.assertEqual(
                    len(comparison.left.frames), len(comparison.right.frames)
                )
                if key in motion.HORIZONS:
                    self.assertEqual(comparison.steps, motion.HORIZONS[key])
                    self.assertEqual(
                        comparison.demand, motion.simulate(key)[0]["vehicles"]
                    )
                else:
                    self.assertEqual(comparison.demand, lane_flow.demand(42))
                    self.assertEqual(
                        comparison.steps, first_flow.TICKS * first_flow.STEPS
                    )
                for replay in (comparison.left, comparison.right):
                    self.assertIsNone(replay.mismatch)
                    self.assertTrue(replay.summary()["matched"])
                    self.assertEqual(len(replay.timing_ms), 2)

    def test_raw_event_and_vehicle_divergence_are_detected_before_metrics(self):
        original = study._run
        for field in ("events", "vehicles", "length"):
            calls = [0]

            def changed(case, seed, alternative, field=field, calls=calls):
                result = original(case, seed, alternative)
                calls[0] += 1
                if calls[0] == 4:  # Second left run, after reversed execution order.
                    if field == "events":
                        result[7]["events"].append("test_event")
                    elif field == "vehicles":
                        result[7]["vehicles"][0]["x"] += 1
                    else:
                        result.pop()
                return result

            with self.subTest(field=field), patch.object(study, "_run", changed):
                comparison = study.compare("brake", repeats=2)
                expected = motion.HORIZONS["brake"] if field == "length" else 7
                self.assertEqual(comparison.left.mismatch, expected)
                self.assertFalse(comparison.left.summary()["matched"])
                self.assertIsNone(comparison.right.mismatch)

    def test_rejects_invalid_comparison_and_unmatched_inputs(self):
        for case, repeats in (("unknown", 2), ("merge", 1)):
            with self.assertRaises(ValueError):
                study.compare(case, repeats=repeats)
        original = study._run
        for mismatch in ("initial", "horizon"):

            def changed(case, seed, alternative, mismatch=mismatch):
                result = original(case, seed, alternative)
                if alternative:
                    if mismatch == "initial":
                        result[0]["vehicles"][0]["x"] += 1
                    else:
                        result.pop()
                return result

            with (
                self.subTest(mismatch=mismatch),
                patch.object(study, "_run", changed),
                self.assertRaises(ValueError),
            ):
                study.compare("brake", repeats=2)

    def test_merge_reserves_both_lanes_and_preserves_positive_gaps(self):
        comparison = self.comparisons["merge"]
        for replay in (comparison.left, comparison.right):
            grants = [
                e for f in replay.frames for e in f["events"] if e.startswith("grant:")
            ]
            self.assertEqual(grants, ["grant:0", "grant:1", "grant:2", "grant:3"])
            self.assertGreater(replay.summary()["min_gap"], 0)
            changing = [
                v for f in replay.frames for v in f["vehicles"] if 0 < v["progress"] < 1
            ]
            self.assertTrue(changing)
            self.assertTrue(all(v["lanes"] == [1, 2] for v in changing))
        both = next(k for k, value in comparison.holds().items() if value == "both")
        focused = study._focus(comparison.right.frames[both], comparison.focus)
        assert focused is not None
        self.assertEqual(len(focused["occupied_lanes"]), 2)

    def test_braking_freezes_distance_path_while_quarter_step_slides(self):
        comparison = self.comparisons["brake"]
        for replay, slides in ((comparison.left, True), (comparison.right, False)):
            stopped = []
            for i in range(motion.STOP_STEP, motion.RESUME_STEP):
                focused = study._focus(replay.frames[i], 0)
                assert focused is not None
                stopped.append(focused)
            self.assertTrue(all(v["speed"] == 0 for v in stopped))
            self.assertEqual(len({v["x"] for v in stopped}), 1)
            self.assertEqual(len({v["y"] for v in stopped}) > 1, slides)
            self.assertEqual(replay.summary()["stopped_slide"] > 0, slides)
            self.assertEqual(replay.summary()["over_budget"] > 0, slides)
        self.assertEqual(comparison.holds(), {4: "stopped", 10: "resume"})

    def test_exit_holds_are_actual_blocked_states_with_matched_completion(self):
        comparison = self.comparisons["exit"]
        for step, name in comparison.holds().items():
            blocked = comparison.right.frames[step]
            self.assertEqual(blocked["blocked"], name == "full")
            self.assertFalse(comparison.left.frames[step]["blocked"])
            self.assertEqual(blocked["one_space"], name == "pocket")
        self.assertGreater(
            comparison.right.summary()["waiting"], comparison.left.summary()["waiting"]
        )
        self.assertGreater(
            comparison.right.summary()["spillback"],
            comparison.left.summary()["spillback"],
        )
        for replay in (comparison.left, comparison.right):
            self.assertEqual(replay.summary()["successful"], len(comparison.demand))
            self.assertEqual(replay.summary()["unfinished"], 0)

    def test_turn_permission_changes_route_outcome_and_not_demand(self):
        comparison = self.comparisons["turn"]
        self.assertEqual(comparison.left.summary()["missed"], 1)
        self.assertEqual(comparison.right.summary()["missed"], 0)
        self.assertEqual(comparison.left.summary()["successful"], 27)
        self.assertEqual(comparison.right.summary()["successful"], 28)
        self.assertEqual(set(comparison.holds().values()), {"miss", "turn"})
        for replay in (comparison.left, comparison.right):
            samples = [
                v for f in replay.frames for v in f["vehicles"] if v["slot"] == 3
            ]
            self.assertTrue(samples)
            self.assertTrue(all(v["in_lane"] == 1 for v in samples))
            self.assertEqual(replay.summary()["completed"], len(comparison.demand))

    def test_metrics_agree_with_independent_replay_reduction(self):
        for case, comparison in self.comparisons.items():
            for replay in (comparison.left, comparison.right):
                travels = []
                for before, after in pairwise(replay.frames):
                    old = {v["id"]: v for v in before["vehicles"]}
                    for vehicle in after["vehicles"]:
                        if vehicle["id"] not in old:
                            continue
                        previous = old[vehicle["id"]]
                        travel = (
                            vehicle["front"] - previous["front"]
                            if case in ("exit", "turn")
                            else hypot(
                                vehicle["x"] - previous["x"],
                                vehicle["y"] - previous["y"],
                            )
                        )
                        self.assertAlmostEqual(vehicle["travel"], travel)
                        travels.append(travel)
                summary = replay.summary()
                self.assertAlmostEqual(summary["max_step"], max(travels))
                gaps = [f["gap"] for f in replay.frames if f["gap"] is not None]
                self.assertEqual(summary["min_gap"], min(gaps) if gaps else None)
                self.assertEqual(
                    summary["peak"], max(f["queued"] for f in replay.frames)
                )
                if case in ("exit", "turn"):
                    self.assertEqual(summary["over_budget"], 0)

    def test_street_gap_counts_changing_approach_and_ignores_unrelated_lanes(self):
        rules = study.scenario("exit", False).rules
        raw = study.scenario("exit", False).run(42, study.HUB)
        template = copy.deepcopy(next(v for f in raw for v in f["vehicles"]))
        start = rules.paths(template["route"], template["in_lane"], study.HUB)[0]
        follower = {
            **template,
            "front": start.length - 40,
            "rear": start.length - 50,
            "occupied_lanes": [1, 2],
            "reserved": False,
        }
        leader = {
            **template,
            "id": "leader",
            "front": start.length - 10,
            "rear": start.length - 20,
            "occupied_lanes": [1],
            "reserved": False,
        }
        frame = {**raw[0], "vehicles": [leader, follower]}
        self.assertEqual(study._street_frame(rules, frame, 0)["gap"], 20)
        follower["occupied_lanes"] = [2]
        self.assertIsNone(study._street_frame(rules, frame, 0)["gap"])

    def test_original_demos_are_measured_separately(self):
        measured = study.originals(42)
        self.assertEqual(
            measured["incident_0004"],
            {"ticks": 60, "merges": 14, "zero_forward_lateral_steps": 14},
        )
        self.assertEqual(measured["junction_0007"]["ticks"], 65)
        self.assertAlmostEqual(measured["junction_0007"]["max_step"], 11 / 12)
        self.assertEqual(measured["junction_0007"]["over_budget"], 0)


if __name__ == "__main__":
    unittest.main()
