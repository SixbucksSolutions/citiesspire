"""Demo placement never needs a live screen or a user's local preferences."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import demo_window
import roadworks_demo


class DemoWindowTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "demo-window.json"
        self.enterContext(patch.object(demo_window, "PREFERENCES", self.path))
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch.object(demo_window, "_frame", return_value=(7, 1, 31)))
        self.root = Mock()
        self.root.winfo_screenwidth.return_value = 3440
        self.root.winfo_screenheight.return_value = 1440
        self.layout = {
            "screen": [3440, 1440],
            "x": 1316,
            "y": 0,
            "width": 2124,
            "height": 1440,
        }

    def save(self, **changes):
        self.path.write_text(json.dumps(self.layout | changes), encoding="utf-8")

    def test_scaled_canvas_fits_inside_visible_frame(self):
        self.save()
        scale = demo_window.fit_demo(self.root, 1320, 858)
        self.root.geometry.assert_called_once_with("2122x1408+1309+0")
        self.assertEqual(round(1320 * scale), 2122)
        self.assertLessEqual(round(858 * scale), 1408)

    def test_height_can_limit_scale(self):
        self.save(height=890, y=100)
        self.assertEqual(demo_window.fit_demo(self.root, 1320, 858), 1)
        self.root.geometry.assert_called_once_with("2122x858+1309+100")

    def test_taskbar_restore_preserves_client_area_including_letterbox(self):
        self.root.state.return_value = "iconic"
        demo_window.fit_demo(self.root, 1320, 858)
        self.root.minsize.assert_called_once_with(1320, 858)
        self.root.minsize.reset_mock()
        self.save()
        demo_window.fit_demo(self.root, 1320, 858)
        self.root.minsize.assert_called_once_with(2122, 1408)

    def test_no_local_file_or_unsuitable_layout_keeps_platform_placement(self):
        self.assertEqual(demo_window.fit_demo(self.root, 1320, 858), 1)
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual(demo_window.fit_demo(self.root, 1320, 858), 1)
        for change in (
            {"x": True},
            {"y": -1},
            {"x": 1317},
            {"width": 0},
            {"screen": [1920, 1080]},
            {"height": None},
        ):
            with self.subTest(change=change):
                self.save(**change)
                self.assertEqual(demo_window.fit_demo(self.root, 1320, 858), 1)
        self.root.geometry.assert_not_called()
        self.root.configure.assert_not_called()

    def test_laptop_still_scales_down_when_undocked(self):
        self.save()
        self.root.winfo_screenwidth.return_value = 1280
        self.root.winfo_screenheight.return_value = 720
        self.assertAlmostEqual(demo_window.fit_demo(self.root, 1320, 858), 626 / 858)
        self.root.geometry.assert_not_called()

    def test_fixed_dashboard_only_changes_origin(self):
        self.save()
        self.assertEqual(demo_window.fit_demo(self.root, 1040, 720, fixed=True), 1)
        self.root.geometry.assert_called_once_with("+1309+0")

    def test_minimize_before_preparing_roadworks(self):
        with (
            patch.object(roadworks_demo.tk, "Tk", return_value=self.root),
            patch.object(roadworks_demo, "RoadworksWindow") as window,
            patch.object(sys, "argv", ["roadworks_demo.py", "--minimized"]),
        ):
            window.side_effect = lambda *_: self.root.iconify.assert_called_once_with()
            roadworks_demo.main()
            window.assert_called_once_with(self.root, 42)
            self.root.mainloop.assert_called_once_with()
