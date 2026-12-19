"""End-to-end lane controls against physical substep occupancy."""

import unittest
from itertools import pairwise

import first_flow as flow
import lane_flow
from lane_controls import Rules

HUB = (576, 424)


class LaneFlowTests(unittest.TestCase):
    def test_demand_repeatability_and_lost_connectivity(self):
        rules = Rules()
        frames = lane_flow.simulate(42, rules, HUB)
        self.assertEqual(frames, lane_flow.simulate(42, rules, HUB))
        self.assertEqual(frames[-1]["completed"], 28)
        self.assertTrue(all(v["arrival"] == 0 for v in frames[0]["vehicles"]))
        disabled = rules.connect("us101", 2, 0)
        for frame in lane_flow.simulate(42, disabled, HUB):
            self.assertEqual(frame["unserved"], 6)
            self.assertEqual(
                frame["completed"] + frame["unfinished"] + frame["unserved"], 28
            )
        with self.assertRaises(ValueError):
            lane_flow.simulate(42, rules.connect("us101", 1, 2), HUB)

    def test_extra_movements_and_early_physical_change(self):
        from lane_controls import change_path

        requests = lane_flow.demand(42)
        self.assertEqual(requests[:24], flow.demand(42, two_way=True))
        self.assertEqual(len(requests), 28)
        self.assertEqual(
            {t["route"] for t in requests},
            {"us101", "i280", "to_us101", "to_i280", "us101_i280", "i280_us101"},
        )
        frames = lane_flow.simulate(42, Rules(), HUB)
        samples = [v for f in frames for v in f["vehicles"] if v["slot"] == 3]
        path = change_path(HUB, 1, 2)
        self.assertEqual(samples[0]["change_from"], 1)
        source = Rules().paths("to_us101", 1, HUB)[0]
        self.assertAlmostEqual(source.length - samples[0]["front"], 120)
        late = lane_flow.simulate(42, Rules(), HUB, late=True)[0]
        late_car = next(v for v in late["vehicles"] if v["slot"] == 3)
        self.assertEqual(samples[0]["front"], late_car["front"])
        self.assertEqual(path.at(samples[0]["front"]), source.at(late_car["front"]))
        moving = [v for v in samples if v["changing"]]
        self.assertTrue(moving)
        self.assertTrue(all(v["occupied_lanes"] == [1, 2] for v in moving))
        clear = next(v for v in samples if not v["changing"])
        self.assertGreaterEqual(clear["rear"], path.length - 45)
        self.assertLess(clear["front"], path.length)
        for a, b in pairwise(samples):
            self.assertAlmostEqual(b["front"] - a["front"], b["speed"] / flow.STEPS)
            if b["speed"] == 0:
                self.assertEqual(path.at(a["front"]), path.at(b["front"]))
        self.assertEqual(frames[-1]["completed"], 28)
        self.assertEqual(frames[-1]["groups"]["cross_car"]["completed"], 2)
        self.assertEqual(frames[-1]["groups"]["cross_truck"]["completed"], 2)

    def test_body_lock_spacing_and_connections(self):
        rules = Rules()
        frames = lane_flow.simulate(42, rules, HUB, blocked=True, late=True)
        self.assertGreater(
            frames[-1]["spillback"],
            lane_flow.simulate(42, rules, HUB, late=True)[-1]["spillback"],
        )
        self.assertEqual(frames[-1]["missed"], 1)
        self.assertEqual(frames[-1]["successful"], 27)
        for previous, frame in pairwise(frames):
            old = {v["slot"]: v for v in previous["vehicles"]}
            crossing = []
            for v in frame["vehicles"]:
                entry, box, _ = rules.paths(v["route"], v["in_lane"], HUB)
                if frame["tick"] < flow.RELEASE_TICK and v["destination"] == "bridge":
                    self.assertLessEqual(v["front"], entry.length)
                if entry.length < v["front"] and v["rear"] <= entry.length + box.length:
                    crossing.append(v)
                    self.assertEqual(v["slot"], frame["owner"])
                    self.assertEqual(v["lane"], v["in_lane"])
                if v["slot"] in old:
                    before = old[v["slot"]]
                    self.assertGreaterEqual(v["front"], before["front"])
                    self.assertAlmostEqual(
                        v["front"] - before["front"], v["speed"] / flow.STEPS
                    )
                    self.assertLessEqual(
                        before["speed"] - v["speed"], flow.BRAKING / flow.STEPS + 1e-7
                    )
                for other in frame["vehicles"]:
                    if other["slot"] == v["slot"]:
                        continue
                    other_entry, other_box, _ = rules.paths(
                        other["route"], other["in_lane"], HUB
                    )
                    if (
                        v["origin"] == other["origin"]
                        and v["in_lane"] == other["in_lane"]
                        and other["front"] > v["front"]
                        and other["rear"] <= entry.length
                    ):
                        self.assertGreaterEqual(
                            other["rear"] - v["front"], flow.GAP - 1e-7
                        )
                    if (
                        v["destination"] == other["destination"]
                        and v["out_lane"] == other["out_lane"]
                    ):
                        own = v["front"] - entry.length - box.length
                        ahead = other["front"] - other_entry.length - other_box.length
                        if ahead > max(0, own):
                            self.assertGreaterEqual(
                                ahead - other["length"] - own, flow.GAP - 1e-7
                            )
            self.assertLessEqual(len(crossing), 1)

    def test_late_advice_resolves_at_cutoff_on_same_physical_lane(self):
        rules = Rules().connect("to_i280", 1, 1)
        frames = lane_flow.simulate(42, rules, HUB, late=True)
        samples = [v for f in frames for v in f["vehicles"] if v["slot"] == 3]
        self.assertEqual(samples[0]["route"], "to_us101")
        self.assertTrue(any(v["route"] == "to_i280" for v in samples))
        self.assertTrue(all(v["in_lane"] == 1 for v in samples))
        self.assertEqual(frames[-1]["missed"], 0)
        self.assertEqual(frames[-1]["successful"], 28)
        for a, b in pairwise(samples):
            self.assertAlmostEqual(b["front"] - a["front"], b["speed"] / flow.STEPS)

    def test_stop_hold_and_priority_arbitration(self):
        rules = Rules().set_control("bridge", "stop")
        frames = lane_flow.simulate(42, rules, HUB)
        self.assertGreater(frames[-1]["stops"], 0)
        for slot in range(2, 24, 4):
            stationary = 0
            entered = False
            for frame in frames:
                v = next((v for v in frame["vehicles"] if v["slot"] == slot), None)
                if v is None:
                    continue
                line = rules.paths(v["route"], v["in_lane"], HUB)[0].length
                if abs(v["front"] - line) < 1e-8 and v["speed"] == 0:
                    stationary += 1
                if v["front"] > line:
                    entered = True
                    self.assertGreaterEqual(stationary, flow.STEPS)
                    break
            self.assertTrue(entered)
        a = lane_flow.simulate(42, Rules().set_control("bridge", "yield"), HUB)
        b = lane_flow.simulate(
            42,
            Rules()
            .set_control("bridge", "priority")
            .set_control("us101", "yield")
            .set_control("i280", "yield"),
            HUB,
        )
        first_a = next(f["owner"] for f in a if f["owner"] is not None)
        first_b = next(f["owner"] for f in b if f["owner"] is not None)
        self.assertNotEqual(first_a, first_b)
        self.assertIn(first_b, (2, 3))


if __name__ == "__main__":
    unittest.main()
