"""Headless tests for directed map geometry and scaled gate interaction."""

import unittest
from itertools import pairwise
from unittest.mock import patch

from path_view import (
    GEOMETRY,
    RED,
    PathView,
    connector,
    gate_at,
    point_on,
    route_geometry,
)


class PathGeometryTests(unittest.TestCase):
    def test_distance_interpolation_follows_bypass_instead_of_chord(self):
        points = GEOMETRY["west_loop"]
        self.assertEqual(point_on(points, 0), points[0])
        self.assertEqual(point_on(points, 1), points[-1])
        middle = point_on(points, 0.5)
        self.assertLess(middle[0], 210)
        self.assertGreater(middle[1], 180)

    def test_continuous_return_connectors_match_segment_ends(self):
        path = ("s_in", "ba", "west_loop", "s_out")
        for first, second in pairwise(path):
            points = connector(first, second)
            self.assertEqual(points[0], GEOMETRY[first][-1])
            self.assertEqual(points[-1], GEOMETRY[second][0])
        route = route_geometry(path)
        self.assertEqual(route[0], (515, 405))
        self.assertEqual(route[-1], (337, 405))

    def test_directional_gates_do_not_select_other_road_or_median(self):
        self.assertEqual(gate_at(515, 394), "s_in")
        self.assertEqual(gate_at(337, 394), "s_out")
        self.assertEqual(gate_at(337, 48), "n_in")
        self.assertEqual(gate_at(515, 48), "n_out")
        self.assertIsNone(gate_at(426, 394))
        self.assertIsNone(gate_at(515, 221))

    def test_opposite_bypasses_rotate_exactly(self):
        west = GEOMETRY["west_loop"]
        east = GEOMETRY["east_loop"]
        self.assertEqual(tuple((852 - x, 442 - y) for x, y in west), east)

    def test_ordered_badge_keeps_turns_open_and_closed_loop_is_named(self):
        with patch("path_view.tk.Canvas") as canvas_type:
            view = PathView(None, 1, lambda key: None)
            view.draw(
                {},
                ("s_in", "ba", "s_out"),
                (),
                "s_in",
                "s_out",
                True,
                0,
                closed_loop="west_loop",
            )
            canvas = canvas_type.return_value
            labels = [
                call.kwargs.get("text") for call in canvas.create_text.call_args_list
            ]
            self.assertIn("B → A   /   NO U-TURN", labels)
            self.assertIn("ordered sequence only", labels)
            self.assertEqual(labels.count("BYPASS CLOSED"), 1)
            self.assertFalse(
                any(
                    call.kwargs.get("outline") == RED
                    for call in canvas.create_oval.call_args_list
                )
            )

    def test_gate_labels_are_drawn_before_tracked_vehicle(self):
        with patch("path_view.tk.Canvas") as canvas_type:
            view = PathView(None, 1, lambda key: None)
            frame = {
                "vehicles": [{"link": "s_in", "progress": 0, "slot": 0, "kind": "car"}]
            }
            view.draw(frame, (), (), "s_in", "s_out", False, 0)
            calls = canvas_type.return_value.method_calls
            vehicle_index = next(
                i for i, call in enumerate(calls) if call[0] == "create_polygon"
            )
            gate_indices = [
                i
                for i, call in enumerate(calls)
                if call[0] == "create_text"
                and call.kwargs.get("text") in ("↑ ENTER", "↓ EXIT")
            ]
            self.assertTrue(gate_indices)
            self.assertTrue(all(i < vehicle_index for i in gate_indices))


if __name__ == "__main__":
    unittest.main()
