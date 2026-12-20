"""Mock-study playback navigation and diagnostic contract tests."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

from busy_playback import Playback
from busy_telemetry import safe_fields
from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from playtest_events import PlaytestReader


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {
        "peak": 1,
        "reserve": 2,
        "before": 3,
        "transfer": 4,
        "receive": 5,
        "release": 6,
        "exit": 9,
        "final": 12,
    }

    def setup(self):
        return {"scenario": "busy_merge"}

    def sample(self, step):
        return {"step": step, "vehicles": []}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "owner": -1,
            "x": -1.25,
            "requested": 1,
            "passed": True,
            "secret": "omit",
        }


class PlaybackTests(unittest.TestCase):
    def test_navigation_and_recording(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            # Exported frames are already complete before any UI navigation.
            assert p.trace.turn_path is not None
            before = p.trace.turn_path.read_bytes()
            self.assertIn(b"busy_frame", before)
            p.speed = 4
            for hold in (1, 2, 3, 4, 5, 6, 9, 12):
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, hold)
            p.seek(0)
            p.seek(12)
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            run = p.trace.run_id
            p.play()
            self.assertEqual(p.step, 0)
            self.assertTrue(p.running)
            self.assertNotEqual(p.trace.run_id, run)
            with self.assertRaises(ValueError):
                p.seek(True)
            p.close()

    def test_verified_preserves_original_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            reader.poll()
            original = p.trace.run_id
            assert p.trace.turn_path is not None
            before = p.trace.turn_path.read_bytes()
            p.seek(5)
            p.verified({"passed": True, "matched": 13, "total": 13})
            message = " ".join(reader.poll())
            self.assertIn("busy_verified=1", message)
            self.assertIn("busy_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("busy_step=2", " ".join(reader.poll()))
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            for bad in (
                {"passed": True, "matched": True, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(bad)
            p.close()

    def test_closed_fields(self):
        self.assertEqual(
            safe_fields(
                {
                    "x": float("nan"),
                    "owner": 2,
                    "held": 3,
                    "phase": "private",
                    "step": 1.2,
                    "executor": True,
                }
            ),
            {},
        )
        self.assertEqual(
            safe_fields({"x": -1.25, "owner": -1, "held": 6, "phase": "reserve"}),
            {"x": -1.25, "owner": -1, "held": 6, "phase": "reserve"},
        )

    def test_lane_reservation_masks(self):
        for mask in (0, 2, 4, 6):
            self.assertEqual(
                safe_fields({"held": mask, "fixed_held": mask}),
                {"held": mask, "fixed_held": mask},
            )
        for mask in (-1, 1, 3, 5, 7, 8, True):
            self.assertEqual(safe_fields({"held": mask, "fixed_held": mask}), {})

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("busy_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Peak",
                "Reserve",
                "Before",
                "Transfer",
                "Receive",
                "Release",
                "Exit",
                "Final",
            ):
                self.assertIsNotNone(_label(label))
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "busy", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("peak", "reserve", "before", "transfer"):
                log.emit(
                    run_id=run,
                    demo="busy",
                    surface="main",
                    button=1,
                    x=1,
                    y=1,
                    action=action,
                    state=state,
                )
            clicks = ClickReader(Path(directory), p.trace.session_id).poll()
            self.assertEqual(len(clicks), 1)
            message = clicks[0]
            self.assertLess(message.index("peak"), message.index("reserve"))
            self.assertLess(message.index("before"), message.index("transfer"))
            self.assertEqual(
                safe_fields(
                    {"phase": "secret", "requested": -1, "owner": -1, "step": 1.2}
                ),
                {"owner": -1},
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
