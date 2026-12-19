"""Headless geography and native image contract checks."""

import unittest

from first_terrain import _fields, _ppm, is_land


class BareTerrainTests(unittest.TestCase):
    def test_editor_corridor_is_on_peninsula(self):
        for x in range(515, 634, 8):
            for y in range(342, 501, 8):
                self.assertTrue(is_land(x, y), (x, y))
        for end in ((668, 606), (422, 575), (685, 239)):
            for step in range(101):
                ratio = step / 100
                x = 574 + (end[0] - 574) * ratio
                y = 421 + (end[1] - 421) * ratio
                self.assertTrue(is_land(x, y), (x, y))

    def test_water_and_bounds(self):
        for point in ((60, 400), (850, 350), (400, 40), (-1, 500), (500, 768)):
            self.assertFalse(is_land(*point), point)

    def test_relief_and_native_ppm(self):
        mask, elevation, distance = _fields()
        peak = (399 // 2) * 480 + 415 // 2
        flat = (360 // 2) * 480 + 530 // 2
        self.assertTrue(mask[peak])
        self.assertGreater(elevation[peak], elevation[flat] + 0.4)
        self.assertGreater(distance[peak], 0)
        for scale in (1, 0.875, 0.75, 0.625, 0.5):
            width, height = round(960 * scale), round(768 * scale)
            header = f"P6\n{width} {height}\n255\n".encode()
            data = _ppm(scale)
            self.assertTrue(data.startswith(header))
            self.assertEqual(len(data), len(header) + width * height * 3)


if __name__ == "__main__":
    unittest.main()
