"""Headless checks for physical map placement and parcel selection."""

import unittest

import street_catalog as catalog
import street_view as view


class GeometryTests(unittest.TestCase):
    def test_draw_all_layouts_without_a_display(self):
        class Canvas:
            def __init__(self):
                self.operations = []

            def delete(self, _tag):
                self.operations.clear()

            def create_rectangle(self, *coords, **options):
                self.operations.append(("rectangle", coords, options))

            def create_line(self, *coords, **options):
                self.operations.append(("line", coords, options))

            def create_text(self, *coords, **options):
                self.operations.append(("text", coords, options))

            def create_oval(self, *coords, **options):
                self.operations.append(("oval", coords, options))

        canvas = Canvas()
        renderer = object.__new__(view.StreetView)
        renderer.scale = 1
        renderer.__dict__["canvas"] = canvas
        for key in catalog.KEYS:
            for preview in (False, True):
                renderer.draw(
                    catalog.load(key),
                    {"green": {"A": "horizontal"}},
                    preview=preview,
                    slot=0,
                    bypass=False,
                    selected=catalog.PARCELS[0].id,
                )
                labels = [
                    options["text"]
                    for kind, _, options in canvas.operations
                    if kind == "text"
                ]
                self.assertIn("CLOSED", labels)
                self.assertIn("EW GO", labels)
                self.assertIn("JUNCTION A", labels)
                for _, coords, _ in canvas.operations:
                    self.assertTrue(all(0 <= x <= view.WIDTH for x in coords[::2]))
                    self.assertTrue(all(0 <= y <= view.HEIGHT for y in coords[1::2]))

    def test_parcel_centers_select_their_stable_identity(self):
        for parcel in catalog.PARCELS:
            x1, y1, x2, y2 = parcel.lot
            point = view.project((x1 + x2) / 2, (y1 + y2) / 2)
            self.assertEqual(view.parcel_at(*point), parcel.id)
        self.assertIsNone(view.parcel_at(0, 0))
        self.assertIsNone(view.parcel_at(*view.project(50, 0)))

    def test_lane_positions_include_every_physical_part(self):
        for key in catalog.KEYS:
            street = catalog.load(key)
            centers = view.lane_centers(street)
            edge = -street.width / 2
            for part in street.parts:
                if part.kind == "travel":
                    self.assertAlmostEqual(centers[part.key], edge + part.width / 2)
                    a = view.vehicle_point(street, part.key, 0)
                    b = view.vehicle_point(street, part.key, 1)
                    self.assertIsNotNone(a)
                    self.assertIsNotNone(b)
                    assert a is not None and b is not None
                    self.assertEqual(a[1], b[1])
                    self.assertEqual(a[0] < b[0], part.direction == "east")
                edge += part.width
            self.assertAlmostEqual(edge, street.width / 2)

    def test_only_local_links_draw_and_progress_is_bounded(self):
        street = catalog.load("base")
        self.assertIsNone(view.vehicle_point(street, "n_in", 0.5))
        self.assertEqual(
            view.vehicle_point(street, "ab", -1), view.vehicle_point(street, "ab", 0)
        )
        for link in ("ab_bypass", "ba_bypass"):
            a = view.vehicle_point(street, link, 0)
            b = view.vehicle_point(street, link, 1)
            assert a is not None and b is not None
            self.assertEqual(a[0] < b[0], link == "ab_bypass")
            self.assertTrue(
                a[1] < view.project(0, -34)[1] or a[1] > view.project(0, 34)[1]
            )


if __name__ == "__main__":
    unittest.main()
