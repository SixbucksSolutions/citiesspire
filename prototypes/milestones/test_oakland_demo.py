"""Exercise the Oakland map and pause controls without native UI input."""

import unittest
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import Mock

from oakland_demo import STOPS, OaklandWindow, project
from oakland_study import Study
from twoway_demo import CORAL, GOLD, INK, MINT, NAVY, PAPER, SLATE, WASH


class OaklandDemoTests(unittest.TestCase):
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
        self.assertLess(project((0, 72))[1], project((0, 240))[1])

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
                    self.assertIn("Entry 2 → L_W3", texts)
                    self.assertIn("L_E2 → Exit 2", texts)
                    self.assertIn("L_E3 → lower road", texts)
                app.view.create_line.assert_called()
                # Real button hit rectangles must remain disjoint at every
                # selection, including both rows of the 16-movement inventory.
                for i, (a, b, c, d, _) in enumerate(app.buttons):
                    for e, f, g, h, _ in app.buttons[i + 1 :]:
                        self.assertFalse(a < g and e < c and b < h and f < d)

    def test_ramp_highlight_preserves_all_continuing_through_paths(self):
        study = Study()
        for selected in study.connections:
            if selected["ramp"] is None:
                continue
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
                if call.args[1] == GOLD and call.args[2] == 5
            ]
            self.assertEqual(len(highlighted), 1)
            self.assertTrue(all(point[0] >= 1280 for point in highlighted[0]))
            continuous = [
                call.args[0] for call in app.line.call_args_list if call.args[1] == MINT
            ]
            self.assertEqual(len(continuous), 10)
            self.assertIn("continues straight", app.selection_detail())
            self.assertIn(
                "diverges" if selected["direction"] == "east" else "merges",
                app.selection_detail(),
            )
            self.assertEqual(app.view.create_oval.call_count, 3)


if __name__ == "__main__":
    unittest.main()
