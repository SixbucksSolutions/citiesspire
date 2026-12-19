"""Actuated queue calls, phase bounds and physical bridge-entry gates."""

import json
import unittest
from itertools import combinations
from types import SimpleNamespace

from motion import GAP
from signals import ActuatedSignal
from warning import WarningFlow, make_city


def detector(lane=0, speed=0, front=0):
    return SimpleNamespace(lane=lane, speed=speed, front=front)


class SignalTests(unittest.TestCase):
    def test_queue_selection_and_prediction_updates(self):
        signal = ActuatedSignal()
        first = signal.advance(1, (), (detector(),))
        self.assertEqual(first["green"], "surface")
        self.assertEqual(first["lanes"]["surface"]["waiting"], 1)
        self.assertIsNone(first["max_remaining"])
        second = signal.advance(2, (detector(),), (detector(),))
        self.assertEqual(second["max_remaining"], 7)
        self.assertEqual(second["next_green"]["freeway"], [3, 8])
        json.dumps(second, allow_nan=False)

    def test_competing_calls_get_bounded_service_and_clearance(self):
        signal = ActuatedSignal()
        records = [
            signal.advance(t, (detector(),), (detector(),)) for t in range(1, 30)
        ]
        self.assertEqual(
            [r["green"] for r in records[:10]], ["freeway"] * 8 + [None, "surface"]
        )
        self.assertEqual(records[8]["next_green"]["surface"], [1, 1])
        self.assertEqual(records[9]["next_green"]["surface"], [0, 0])
        self.assertEqual(records[17]["green"], None)
        self.assertEqual(records[18]["green"], "freeway")

    def test_detector_extends_but_empty_green_gaps_after_minimum(self):
        signal = ActuatedSignal()
        signal.advance(1, (), ())
        for tick in (2, 3):
            self.assertEqual(
                signal.advance(tick, (), (detector(),))["green"], "freeway"
            )
        self.assertIsNone(signal.advance(4, (), (detector(),))["green"])
        self.assertEqual(signal.advance(5, (), (detector(),))["green"], "surface")

    def test_real_gates_safety_conservation_and_replay(self):
        def run():
            city, flow = make_city(), WarningFlow()
            flow.controller = ActuatedSignal()
            records = []
            arrivals, departures = set(), set()
            for _ in range(140):
                before = {b.trip.id: "freeway" for b in flow.freeway.bodies}
                before.update({b.trip.id: "surface" for b in flow.surface})
                event = city.step(lambda work, items: work(items), flow=flow)
                arrivals.update(event["arrivals"])
                departures.update(v["id"] for v in event["crossings"])
                self.assertEqual(len(arrivals), len(city.waiting) + len(departures))
                self.assertLessEqual(len(event["crossings"]), 2)
                for trip in flow.frames[-1].departures:
                    assert flow.signal is not None
                    self.assertEqual(before[trip.id], flow.signal["green"])
                for frame in flow.frames:
                    for (ra, a), (rb, b) in combinations(frame.bodies.values(), 2):
                        if ra != rb:
                            continue
                        la = (
                            {0, 1}
                            if 0 < getattr(a, "lateral", 0) < 1
                            else {getattr(a, "lane", 0)}
                        )
                        lb = (
                            {0, 1}
                            if 0 < getattr(b, "lateral", 0) < 1
                            else {getattr(b, "lane", 0)}
                        )
                        if la & lb:
                            leader, follower = sorted(
                                (a, b), key=lambda body: -body.front
                            )
                            self.assertGreaterEqual(leader.rear - follower.front, GAP)
                records.append((event, flow.signal, tuple(flow.frames)))
            self.assertTrue(departures)
            return records

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
