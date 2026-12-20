"""Exercise the Oakland map and pause controls without native UI input."""

import unittest
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import Mock, patch

from oakland_demo import STOPS, OaklandWindow, project
from oakland_study import Study
from oakland_view import FAN
from shore_view import SHIELD
from twoway_demo import CORAL, GOLD, INK, MINT, NAVY, PAPER, SLATE, WASH


class OaklandDemoTests(unittest.TestCase):
    def test_new_window_has_distinct_native_title(self):
        root = Mock()
        with patch("oakland_demo.ComparisonWindow.__init__"):
            OaklandWindow(root, study=Mock())
        root.title.assert_called_once_with("CitiesSpire · Oakland 2 · Plaza and Maze")

    def test_labels_have_seven_to_one_contrast(self):
        def luminance(color):
            channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [
                n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4
                for n in channels
            ]
            return sum(
                n * weight
                for n, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
            )

        for foreground, background in (
            (PAPER, NAVY),
            (PAPER, FAN),
            (PAPER, SHIELD),
            (MINT, NAVY),
            (GOLD, NAVY),
            (CORAL, NAVY),
            (SLATE, PAPER),
            (SLATE, WASH),
            (INK, WASH),
        ):
            light, dark = sorted(
                (luminance(foreground), luminance(background)), reverse=True
            )
            self.assertGreaterEqual((light + 0.05) / (dark + 0.05), 7)

    def test_selection_and_audit_cancel_pending_motion(self):
        app = OaklandWindow.__new__(OaklandWindow)
        app.cancel = Mock()
        app.draw = Mock()
        app.p = SimpleNamespace(select=Mock(), audit=Mock(), step=31)
        app.select(5)
        app.p.select.assert_called_once_with(5)
        app.audit(True)
        app.p.audit.assert_called_once_with(True)
        self.assertEqual(app.p.step, 31)
        self.assertEqual(app.cancel.call_count, 2)
        self.assertEqual(app.draw.call_count, 2)

    def test_projection_preserves_shore_and_deck_order(self):
        self.assertLess(project((380, 0))[0], project((1280, 0))[0])
        self.assertLess(project((1280, 0))[0], project((1500, 0))[0])
        self.assertLess(project((0, 240))[1], project((0, 72))[1])
        for base in (72, 240):
            self.assertLess(project((380, base))[1], project((380, base + 24))[1])

    def test_lane_label_spacing_is_independent_of_road_pitch(self):
        app = OaklandWindow.__new__(OaklandWindow)
        app.view = Mock()
        app.study = Study()
        app.p = SimpleNamespace(step=0)
        for scale in (0.7, 1.0, 1.6):
            app.scale = scale
            app.view.reset_mock()
            app.map(app.study.connections[0])
            labels = sorted(
                c.args[1]
                for c in app.view.create_text.call_args_list
                if c.kwargs["text"].startswith("L_")
            )
            self.assertEqual(len(labels), 10)
            self.assertGreaterEqual(
                min(y - x for x, y in pairwise(labels)),
                int(scale * 22),
            )

    def test_recording_failure_remains_distinct_from_audit_copy(self):
        app = OaklandWindow.__new__(OaklandWindow)
        app.scale = 1
        app.view = Mock()
        app.study = Study(seed=42)
        app.p = SimpleNamespace(fault=True)
        app.proof = {"passed": False, "first": {"step": 27}}
        app.evidence()
        texts = [call.kwargs["text"] for call in app.view.create_text.call_args_list]
        self.assertIn("Test copy", texts)
        self.assertIn("Window recording", texts)
        self.assertIn("FAILED", texts)
        self.assertIn("First difference at step 27", texts)
        self.assertIn("Audit faults are separate from replay.", texts)

    def test_all_paths_and_fault_states_draw_with_concrete_evidence(self):
        study = Study(seed=42)
        for fault in (False, True):
            for index in range(16):
                app = OaklandWindow.__new__(OaklandWindow)
                app.scale = 1
                app.view = Mock()
                app.buttons = []
                app.title = "Oakland"
                app.proof = None
                app.study = study
                app.p = SimpleNamespace(
                    index=index,
                    fault=fault,
                    step=0,
                    end=study.end,
                    running=False,
                    complete=False,
                    speed=2,
                )
                app.draw()
                texts = [
                    call.kwargs["text"] for call in app.view.create_text.call_args_list
                ]
                for label in (
                    "Exit 2",
                    "Entry 2",
                    "Test gaps",
                    "Restore",
                    "Check replay",
                    "Window recording" if app.proof else "Study comparison",
                ):
                    self.assertIn(label, texts)
                for _, label in STOPS:
                    self.assertIn(label, texts)
                for direction in ("E", "W"):
                    for lane in range(1, 6):
                        self.assertIn(f"L_{direction}{lane}", texts)
                self.assertIn("Test copy" if fault else "Actual graph", texts)
                if fault:
                    self.assertIn("Entry 2 → Fan 5", texts)
                    self.assertIn("E approach 2 → Exit 2", texts)
                    self.assertIn("L_E3 → lower road", texts)
                app.view.create_line.assert_called()
                # Real button hit rectangles must remain disjoint at every
                # selection, including both rows of the 16-movement inventory.
                for i, (a, b, c, d, _) in enumerate(app.buttons):
                    for e, f, g, h, _ in app.buttons[i + 1 :]:
                        self.assertFalse(a < g and e < c and b < h and f < d)

    def test_each_selection_highlights_its_physical_routes(self):
        study = Study()
        for selected in study.connections:
            app = OaklandWindow.__new__(OaklandWindow)
            app.study = study
            app.p = SimpleNamespace(step=0, index=selected["index"])
            app.view = Mock()
            app.scale = 1
            app.line = Mock()
            app.map(selected)
            highlighted = [
                call.args[0]
                for call in app.line.call_args_list
                if call.args[1] == GOLD and call.args[2] == 2
            ]
            self.assertEqual(
                highlighted,
                [study.routes[i]["points"] for i in selected["routes"]],
            )
            self.assertIn("estimates", app.selection_detail())
            texts = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
            for label in (
                "16 METER",
                "20 TOLL",
                "8 LANES",
                "6 + 2 I-880",
                "I-880",
                "Berkeley",
                "Hayward",
                "Eastshore",
                "Oakland",
            ):
                self.assertIn(label, texts)
            self.assertEqual(app.view.create_polygon.call_count, 7)
            self.assertEqual(
                app.view.create_oval.call_count, len(study.sample(0)["vehicles"])
            )

    def test_projected_station_lanes_remain_distinct_and_inside_map(self):
        for x, low, count in ((1500, 336, 16), (1750, 288, 20)):
            points = [project((x, low + i * 24)) for i in range(count)]
            self.assertEqual(len(set(points)), count)
            self.assertTrue(all(305 <= y <= 433 for _, y in points))
            self.assertGreater(min(b[1] - a[1] for a, b in pairwise(points)), 6)
        for x, count in ((1500, 8), (1750, 6)):
            points = [project((x, i * 24)) for i in range(count)]
            self.assertEqual(len(set(points)), count)
            self.assertTrue(all(504 <= y <= 607 for _, y in points))

    def test_i580_is_below_i80_on_both_approaches(self):
        study = Study()
        for direction in ("east", "west"):
            group = [r for r in study.routes if r["direction"] == direction]
            through = [r for r in group if r["road"] == "I-80"]
            ramps = [r for r in group if r["ramp"] is not None]
            self.assertTrue(through)
            self.assertTrue(ramps)
            # Both physical connector bundles lie entirely below the I-80
            # bundle at the Oakland boundary, without reversing driver sides.
            boundary = -1 if direction == "east" else 0
            self.assertLess(
                max(project(r["points"][boundary])[1] for r in through),
                min(project(r["points"][boundary])[1] for r in ramps),
            )


if __name__ == "__main__":
    unittest.main()
