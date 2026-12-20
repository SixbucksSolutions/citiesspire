"""Display-free geometry checks for directed diamond vehicle playback."""

import unittest
from unittest.mock import Mock

from diamond_network import STOCK
from diamond_view import GEOMETRY, DiamondView, connector, point_on, vehicle_point


class DiamondGeometryTests(unittest.TestCase):
    def test_distance_interpolation_and_clamping(self):
        points = ((0.0, 0.0), (3.0, 0.0), (3.0, 7.0))
        self.assertEqual(point_on(points, 0.5), (3.0, 2.0))
        self.assertEqual(point_on(points, -1), points[0])
        self.assertEqual(point_on(points, 2), points[-1])

    def test_transition_preserves_both_lane_endpoints(self):
        for first, second in (
            ("eb_outer", "eb_off"),
            ("eb_inner", "eb_main"),
            ("eb_off", "ba"),
            ("ba", "n_out"),
            ("eb_main", "next_exit"),
            ("wb_off", "ab"),
        ):
            with self.subTest(first=first, second=second):
                points = connector(first, second)
                self.assertEqual(points[0], GEOMETRY[first][-1])
                self.assertEqual(points[-1], GEOMETRY[second][0])
                car = {"link": first, "next": second, "crossing": True, "progress": 0}
                self.assertEqual(vehicle_point(car), points[0])
                car["progress"] = 1
                self.assertEqual(vehicle_point(car), points[-1])

    def test_lane_separation_and_direction(self):
        self.assertLess(GEOMETRY["eb_inner"][0][1], GEOMETRY["eb_outer"][0][1])
        for key in ("eb_inner", "eb_outer", "eb_main", "eb_out"):
            self.assertLess(GEOMETRY[key][0][0], GEOMETRY[key][-1][0])
        for key in ("wb_inner", "wb_outer", "wb_main", "wb_out"):
            self.assertGreater(GEOMETRY[key][0][0], GEOMETRY[key][-1][0])

    def test_exit_lanes_diverge_before_their_ramps(self):
        # Dedicated exit lanes cannot look like continuing through lanes.
        for outer, inner in (("eb_outer", "eb_inner"), ("wb_outer", "wb_inner")):
            start_gap = abs(GEOMETRY[outer][0][1] - GEOMETRY[inner][0][1])
            end_gap = abs(GEOMETRY[outer][-1][1] - GEOMETRY[inner][-1][1])
            self.assertGreaterEqual(end_gap, start_gap + 24)

    def test_every_legal_transition_is_painted_and_missing_ramp_is_excluded(self):
        class Canvas:
            def __init__(self):
                self.lines = []

            def create_line(self, *coords, **_options):
                self.lines.append(coords)

        for missing in (None, "eb_off"):
            canvas = Canvas()
            view = DiamondView(canvas, 1)
            available = set(GEOMETRY) - {missing}
            view._connections(available, surface=True)
            view._connections(available, surface=False)
            for first, targets in STOCK.network().moves.items():
                for second in targets:
                    coords = tuple(
                        v for point in connector(first, second) for v in point
                    )
                    if first in available and second in available:
                        self.assertIn(coords, canvas.lines)
                    else:
                        self.assertNotIn(coords, canvas.lines)

    def test_ramp_vehicles_are_visible_above_their_join(self):
        for ramp, target in (("eb_on", "eb_out"), ("wb_on", "wb_out")):
            canvas = Mock()
            frame = {
                "vehicles": [
                    {
                        "slot": 0,
                        "link": ramp,
                        "next": target,
                        "crossing": True,
                        "progress": 0.5,
                    }
                ],
                "green": {"A": "surface", "B": "surface"},
            }
            DiamondView(canvas, 1).draw(STOCK, frame, (ramp, target), 0)
            body = next(
                i
                for i, call in enumerate(canvas.mock_calls)
                if call[0] == "create_oval" and call.kwargs.get("outline") == "#25e1e5"
            )
            self.assertFalse(
                any(call[0] == "create_line" for call in canvas.mock_calls[body + 1 :])
            )

    def test_map_bounds(self):
        for points in GEOMETRY.values():
            for x, y in points:
                self.assertTrue(0 <= x <= 850 and 126 <= y <= 574)


if __name__ == "__main__":
    unittest.main()
