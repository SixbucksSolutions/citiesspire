"""Exercise the SF map and pause controls without native UI input."""

import unittest
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import Mock

from sf_demo import STOPS, SFWindow, project
from sf_study import Study
from twoway_demo import CORAL, GOLD, INK, MINT, NAVY, PAPER, SLATE, WASH


class SFDemoTests(unittest.TestCase):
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
        app = SFWindow.__new__(SFWindow)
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
        self.assertLess(project((0, 0))[0], project((380, 0))[0])
        self.assertLess(project((380, 0))[0], project((1280, 0))[0])
        self.assertLess(project((0, 240))[1], project((0, 72))[1])
        for base in (72, 240):
            self.assertLess(project((0, base))[1], project((0, base + 24))[1])

    def test_unselected_ramps_keep_dashes_and_authored_join_markers(self):
        app = SFWindow.__new__(SFWindow)
        app.view = Mock()
        app.study = Study()
        app.p = SimpleNamespace(step=0)
        app.scale = 1
        app.line = Mock()
        for selected in app.study.connections:
            app.view.reset_mock()
            app.line.reset_mock()
            app.map(selected)
            ramp_lines = [
                call for call in app.line.call_args_list if call.kwargs.get("dashed")
            ]
            self.assertEqual(len(ramp_lines), 2)
            # Both joins persist even while a through connection is selected.
            self.assertEqual(
                app.view.create_oval.call_count,
                2 + len(app.study.sample(0)["vehicles"]),
            )

    def test_lane_label_spacing_is_independent_of_road_pitch(self):
        app = SFWindow.__new__(SFWindow)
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
        app = SFWindow.__new__(SFWindow)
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
            for index in range(12):
                app = SFWindow.__new__(SFWindow)
                app.scale = 1
                app.view = Mock()
                app.buttons = []
                app.title = "SF ramps"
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
                    "Essex entry",
                    "Fremont exit",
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
                    self.assertIn("Essex → L_E3", texts)
                    self.assertIn("L_E2 → L_E3", texts)
                    self.assertIn("L_W3 → lower road", texts)
                app.view.create_line.assert_called()


if __name__ == "__main__":
    unittest.main()
