"""Headless layout checks for the busy comparison window."""

import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

from busy_demo import (
    INK,
    NAVY,
    PAPER,
    ROAD_LEFT,
    ROAD_RIGHT,
    TABS,
    TEAL,
    ZONE_A,
    ZONE_B,
    BusyWindow,
    lane_text,
    road_x,
    worker,
)


class BusyLayoutTests(unittest.TestCase):
    def window(self):
        window = object.__new__(BusyWindow)
        window.view = Mock()
        window.buttons = []
        window.header = Mock()
        window.box = Mock()
        window.text = Mock()
        window.button = Mock()
        window.p = SimpleNamespace(step=1)
        window.proof = None
        data = {
            "phase": "transfer",
            "boundary": 180,
            "load_a": 2,
            "load_b": 8,
            "fixed_a": 8,
            "fixed_b": 2,
            "executor": 0,
            "owner": 1,
            "fixed_executor": 0,
            "fixed_owner": 0,
            "held": 6,
            "fixed_held": 6,
            "completed": 0,
            "queued": 11,
            "requested": 30,
        }
        receipt = SimpleNamespace(owner=1)
        window.study = SimpleNamespace(
            holds={name.lower(): 1 for name in TABS[1:]},
            payload=lambda _: data,
            vehicles=lambda _, shifted: [
                {
                    "slot": 0,
                    "x": 200,
                    "length": 8,
                    "y": 12,
                    "target": 2,
                    "lanes": [1, 2],
                }
            ],
            fixed=SimpleNamespace(frames=[{}, {0: receipt}]),
            shifted=SimpleNamespace(frames=[{}, {0: receipt}]),
            focus_id="vehicle_12345678-1234-1234-1234-123456789012",
            result={
                "passed": True,
                "matched": 764,
                "total": 764,
                "ids": 30,
                "claims": 776,
            },
            metrics={},
        )
        return window

    def test_draw_uses_only_shared_controls_and_nine_tabs(self):
        window = self.window()
        window.draw()
        self.assertEqual(cast(Mock, window.button).call_count, 9)
        self.assertEqual(
            [c.args[3] for c in cast(Mock, window.button).call_args_list], list(TABS)
        )
        cast(Mock, window.header).assert_called_once()

    def test_all_boxes_stay_inside_canvas_and_have_positive_size(self):
        window = self.window()
        window.draw()
        for call in cast(Mock, window.box).call_args_list:
            x, y, width, height, _ = call.args
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
            self.assertGreater(width, 0)
            self.assertGreater(height, 0)
            self.assertLessEqual(x + width, 1320)
            self.assertLessEqual(y + height, 874)

    def test_shared_identity_reservation_and_worker_receipt_are_visible(self):
        window = self.window()
        window.draw()
        labels = [c.args[2] for c in cast(Mock, window.text).call_args_list]
        self.assertIn(window.study.focus_id, labels)
        self.assertIn("Executor A   Owner B", labels)
        self.assertIn("Held lanes 1 + 2", labels)
        self.assertIn("Workers execute ordered phases.", labels)
        self.assertIn("Not measured", " ".join(labels))

    def test_geometry_and_absent_workers(self):
        self.assertEqual(road_x(0), ROAD_LEFT)
        self.assertEqual(road_x(650), ROAD_RIGHT)
        self.assertEqual(lane_text(6), "1 + 2")
        self.assertEqual(lane_text(12), "2 + 3")
        self.assertEqual(worker(-1), "—")
        self.assertEqual(worker(None), "—")

    def test_label_palette_has_aaa_contrast(self):
        def luminance(color):
            values = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [
                v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                for v in values
            ]
            return sum(
                a * b for a, b in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
            )

        for foreground, background in (
            (INK, ZONE_A),
            (INK, ZONE_B),
            (PAPER, NAVY),
            (PAPER, TEAL),
        ):
            a, b = sorted((luminance(foreground), luminance(background)))
            self.assertGreaterEqual((b + 0.05) / (a + 0.05), 7)


if __name__ == "__main__":
    unittest.main()
