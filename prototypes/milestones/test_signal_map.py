"""Headless checks for the signal schematic's committed-distance geometry."""

import math
import unittest
from typing import cast
from unittest.mock import patch

from lane_controls import MOVEMENTS, Rules
from signal_map import SignalMap


class CanvasStub:
    def __init__(self, *args, **kwargs):
        self.items = []

    def delete(self, *_):
        self.items.clear()

    def create_line(self, *args, **kwargs):
        self.items.append((args, kwargs))

    def create_text(self, *args, **kwargs):
        self.items.append((args, kwargs))


class SignalMapTests(unittest.TestCase):
    def make_map(self, scale: float = 1):
        with patch("signal_map.tk.Canvas", CanvasStub):
            return SignalMap(None, scale)

    def test_all_legal_paths_are_continuous_and_in_bounds(self):
        diagram = self.make_map()
        for index in range(2):
            for route in MOVEMENTS:
                for lane in (1, 2):
                    if not Rules().exit_lane(route, lane):
                        continue
                    car = {"route": route, "in_lane": lane}
                    entry, box, departure = Rules().paths(route, lane, (616, 424))
                    for boundary in (entry.length, entry.length + box.length):
                        before = diagram._vehicle_point(index, car, boundary - 1e-7)
                        after = diagram._vehicle_point(index, car, boundary + 1e-7)
                        self.assertLess(math.dist(before, after), 1e-4)
                    for i in range(101):
                        point = diagram._vehicle_point(
                            index,
                            car,
                            (entry.length + box.length + departure.length) * i / 100,
                        )
                        self.assertTrue(24 <= point[0] <= 876)
                        self.assertTrue(60 <= point[1] <= 310)

    def test_right_hand_straight_and_lane_change(self):
        diagram = self.make_map()
        car = {"route": "us101", "in_lane": 2}
        entry, box, _ = Rules().paths("us101", 2, (616, 424))
        for t in (0, 0.25, 0.5, 0.75, 1):
            self.assertAlmostEqual(
                diagram._vehicle_point(0, car, entry.length + t * box.length)[1], 214
            )
        changing = {"route": "to_us101", "in_lane": 1, "change_from": 2}
        self.assertEqual(diagram._vehicle_point(0, changing, 0)[1], 166)

    def test_clearance_conflict_queue_and_focus_at_both_scales(self):
        for scale in (0.75, 1):
            diagram = self.make_map(scale)
            frame = {
                "vehicles": [
                    {
                        "route": "us101",
                        "in_lane": 2,
                        "front": 100,
                        "rear": 82,
                        "id": "selected",
                    }
                ]
            }
            diagram.draw(
                [frame, frame],
                [(), ("us101", "i280")],
                [{"id": "selected", "kind": "truck"}],
                "selected",
            )
            texts = [
                kw.get("text", "") for _, kw in cast(CanvasStub, diagram.canvas).items
            ]
            self.assertIn("Handoff · 1", texts)
            self.assertTrue(any("clearance" in text for text in texts))
            self.assertTrue(any("conflict preview" in text for text in texts))
            self.assertTrue(
                any(
                    kw.get("fill") == "#62e5f5"
                    for _, kw in cast(CanvasStub, diagram.canvas).items
                )
            )


if __name__ == "__main__":
    unittest.main()
