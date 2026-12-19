"""Display-free geometry checks for directed diamond vehicle playback."""

import unittest

from diamond_view import GEOMETRY, connector, point_on, vehicle_point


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

    def test_map_bounds(self):
        for points in GEOMETRY.values():
            for x, y in points:
                self.assertTrue(0 <= x <= 850 and 126 <= y <= 574)


if __name__ == "__main__":
    unittest.main()
