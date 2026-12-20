"""Mock-study playback navigation and diagnostic contract tests."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from playtest_events import PlaytestReader
from weave_playback import Playback
from weave_telemetry import safe_fields


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {"merge": 2, "decision": 2, "cutoff": 5, "fork": 9, "final": 12}

    def setup(self):
        return {"scenario": "exit_weave"}

    def sample(self, step):
        return {"step": step, "vehicles": []}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "open_gap": -1,
            "closed_gap": -1,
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
            self.assertIn(b"weave_frame", before)
            p.speed = 4
            for hold in (2, 5, 9, 12):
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
            self.assertIn("weave_verified=1", message)
            self.assertIn("weave_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("weave_step=2", " ".join(reader.poll()))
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
                    "open_gap": float("nan"),
                    "closed_gap": -0.5,
                    "open_lane": 3,
                    "open_outcome": "secret",
                    "phase": "fork",
                    "closed_gap_bad": 0,
                }
            ),
            {"phase": "fork"},
        )
        self.assertEqual(
            safe_fields(
                {"open_gap": 1.25, "closed_gap": -1, "closed_outcome": "missed"}
            ),
            {"open_gap": 1.25, "closed_gap": -1, "closed_outcome": "missed"},
        )

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("weave_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Merge",
                "Decision",
                "Cutoff",
                "Fork",
                "Final",
            ):
                self.assertIsNotNone(_label(label))
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "weave", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("merge", "decision", "cutoff", "fork"):
                log.emit(
                    run_id=run,
                    demo="weave",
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
            self.assertLess(message.index("merge"), message.index("decision"))
            self.assertLess(message.index("cutoff"), message.index("fork"))
            self.assertEqual(
                safe_fields(
                    {"phase": "secret", "requested": -1, "open_gap": -1, "step": 1.2}
                ),
                {"open_gap": -1},
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
