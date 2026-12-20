"""Display-free checks of real poses, camera projection and drawing boundaries."""

import copy
import unittest

from east_view import Camera, EastView, camera_for


class Canvas:
    def __init__(self):
        self.items = []

    def __getattr__(self, name):
        def record(*coords, **options):
            self.items.append((name, coords, options))

        return record


def frame(x=700, y=12):
    return {
        "step": 100,
        "vehicles": [
            {
                "slot": 0,
                "kind": "car",
                "x": x,
                "y": y,
                "length": 18,
                "lanes": [2, 3],
                "stopped": False,
            },
            {
                "slot": 1,
                "kind": "truck",
                "x": x + 55,
                "y": 24,
                "length": 35,
                "lanes": [2],
                "stopped": False,
            },
        ],
        "counts": {"completed": 0},
    }


class EastViewTests(unittest.TestCase):
    def test_uniform_projection_preserves_lateral_and_longitudinal_motion(self):
        camera = Camera(250, 1.8)
        a, b = camera.point(500, 0), camera.point(501, 12)
        self.assertAlmostEqual(b[0] - a[0], 1.8)
        self.assertAlmostEqual(b[1] - a[1], 21.6)

    def test_follow_tracks_selected_front_and_fixed_views_do_not(self):
        first, later = frame(700), frame(800)
        self.assertEqual(camera_for(first, 0, "follow").start, 420)
        self.assertEqual(camera_for(first, 1, "follow").start, 475)
        self.assertEqual(camera_for(later, 0, "follow").start, 520)
        for name in ("approach", "deck", "receiving", "overview"):
            self.assertEqual(camera_for(first, 0, name), camera_for(later, 0, name))
        self.assertLess(
            camera_for(first, 0, "overview").zoom, camera_for(first, 0, "follow").zoom
        )

    def test_body_uses_actual_front_length_and_intermediate_lateral_pose(self):
        canvas = Canvas()
        view = EastView(canvas, 1)
        view.camera = Camera(0, 1)
        view._vehicle(frame(100, 17)["vehicles"][0], 9)
        bodies = [
            coords for _, coords, opts in canvas.items if opts.get("fill") == "#edae67"
        ]
        self.assertEqual(bodies, [(122, 318, 140, 328)])

    def test_absent_focus_uses_its_own_completion_only(self):
        waiting = {"vehicles": [], "counts": {"completed": 1}, "completed_slots": [1]}
        self.assertEqual(camera_for(waiting, 0, "follow").start, -20)
        self.assertEqual(camera_for(waiting, 1, "follow").start, 875)

    def test_off_camera_vehicles_are_omitted(self):
        canvas = Canvas()
        view = EastView(canvas, 1)
        view.camera = Camera(600, 1.8)
        view._vehicle(frame(100)["vehicles"][0], 0)
        self.assertEqual(canvas.items, [])

    def test_all_camera_drawings_stay_in_parent_region_and_preserve_input(self):
        source = frame()
        original = copy.deepcopy(source)
        for scale in (0.65, 1, 1.5):
            for camera in ("approach", "deck", "receiving", "overview", "follow"):
                canvas = Canvas()
                EastView(canvas, scale).draw(source, slot=0, camera=camera)
                self.assertTrue(canvas.items)
                for _, coords, opts in canvas.items:
                    self.assertEqual(opts["tags"], "crossing")
                    for x in coords[::2]:
                        self.assertTrue(0 <= x <= 1320 * scale)
                    for y in coords[1::2]:
                        self.assertTrue(126 * scale <= y <= 555 * scale)
        self.assertEqual(source, original)


if __name__ == "__main__":
    unittest.main()
