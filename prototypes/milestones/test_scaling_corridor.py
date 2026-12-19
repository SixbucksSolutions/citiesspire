"""Connected streaming pair conservation and repeatability."""

import json
import unittest

import driving_study
from scaling_corridor import STEPS, TICKS, Corridor


class CorridorTests(unittest.TestCase):
    def test_source_matches_driving_lab_at_every_substep(self):
        cases = [("exit", False), ("exit", True), ("turn", False), ("turn", True)]
        for index, (case, alternative) in enumerate(cases):
            a = Corridor(42, index)
            original = driving_study.scenario(case, alternative).run(
                42 + index * 1009, driving_study.HUB
            )
            frame = None
            for tick in range(TICKS):
                turn = a.advance()
                self.assertEqual(len(turn["substeps"]), STEPS)
                for i, (upstream, _) in enumerate(turn["substeps"], 1):
                    frame = original[tick * STEPS + i]
                    self.assertEqual(upstream[:2], [frame["owner"], frame["queued"]])
                    self.assertEqual(
                        upstream[2],
                        [
                            [
                                v[key]
                                for key in (
                                    "slot",
                                    "front",
                                    "speed",
                                    "lane",
                                    "route",
                                    "in_lane",
                                    "out_lane",
                                    "changing",
                                )
                            ]
                            for v in frame["vehicles"]
                        ],
                    )
                assert frame is not None
                self.assertEqual(turn["junctions"][0]["completed"], frame["completed"])

    def test_repeatability_and_real_transfers(self):
        a, b = Corridor(42, 0), Corridor(42, 0)
        transferred = set()
        seen_b = set()
        first = None
        frame = None
        for tick in range(1, TICKS + 1):
            frame = a.advance()
            self.assertEqual(
                json.dumps(frame, sort_keys=True),
                json.dumps(b.advance(), sort_keys=True),
            )
            self.assertEqual(frame["tick"], tick)
            a_ids = {v["id"] for v in frame["junctions"][0]["vehicles"]}
            b_ids = {v["id"] for v in frame["junctions"][1]["vehicles"]}
            self.assertFalse(a_ids & b_ids)
            self.assertEqual(len(a_ids) + len(b_ids), frame["active"])
            for event in frame["events"]:
                self.assertIn(event["substep"], range(1, STEPS + 1))
                if (
                    event["junction"] == 1
                    and event["event"] == "admitted"
                    and event["id"] in a.source
                ):
                    self.assertIn(event["id"], transferred)
            for vehicle in frame["junctions"][1]["vehicles"]:
                if vehicle["id"] in a.source:
                    old = a.source[vehicle["id"]]
                    self.assertEqual(vehicle["created_tick"], old["arrival"])
                    self.assertEqual(vehicle["kind"], old["kind"])
            transferred.update(t["id"] for t in frame["link"])
            seen_b.update(b_ids & a.source.keys())
            if frame["transfers"] and first is None:
                first = tick
            unfinished = sum(j["unfinished"] for j in frame["junctions"])
            self.assertEqual(
                frame["requested"],
                frame["completed"] + unfinished + frame["link_queued"],
            )
        assert first is not None and frame is not None
        self.assertLessEqual(first, 20)
        self.assertTrue(transferred <= seen_b)
        self.assertGreater(frame["completed"], 0)
        self.assertEqual({a.source[i]["kind"] for i in transferred}, {"car", "truck"})
        with self.assertRaises(StopIteration):
            a.advance()

    def test_edited_variant_is_repeatable(self):
        a, b = Corridor(42, 3), Corridor(42, 3)
        for _ in range(20):
            self.assertEqual(a.advance(), b.advance())

    def test_pair_identities_do_not_overlap(self):
        a, b = Corridor(42, 0), Corridor(42, 1)
        self.assertFalse(a.source.keys() & b.source.keys())
