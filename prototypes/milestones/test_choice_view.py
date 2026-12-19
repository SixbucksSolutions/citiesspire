"""Display-free checks for the lane lab's physical coordinate projection."""

import unittest

from choice_view import ZOOM, road_point, vehicle_bounds


class ChoiceGeometryTests(unittest.TestCase):
    def test_mid_change_uses_actual_lateral_position(self):
        start = road_point(100, 0)
        middle = road_point(100, 12)
        finish = road_point(100, 24)
        self.assertEqual(middle, (start[0], (start[1] + finish[1]) / 2))
        self.assertAlmostEqual(finish[1] - start[1], 24 * ZOOM)

    def test_front_bumper_and_body_length(self):
        car = {"x": 140, "y": 9.25, "length": 18}
        left, top, right, bottom = vehicle_bounds(car)
        self.assertEqual((right, (top + bottom) / 2), road_point(140, 9.25))
        self.assertAlmostEqual(right - left, 18 * ZOOM)

    def test_physical_layout_fits_reserved_canvas(self):
        for x, y in ((0, -12), (820, 36), (350, 60), (735, 90)):
            px, py = road_point(x, y)
            self.assertTrue(0 <= px <= 1320 and 126 <= py <= 433)


if __name__ == "__main__":
    unittest.main()
