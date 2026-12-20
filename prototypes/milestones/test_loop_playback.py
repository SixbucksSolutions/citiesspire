"""Mock-study playback navigation and diagnostic contract tests."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from loop_playback import Playback
from loop_telemetry import safe_fields
from playtest_events import PlaytestReader


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {"reserve": 2, "queue": 2, "release": 5, "exit": 9, "final": 12}

    def setup(self):
        return {"scenario": "queued_merge"}

    def sample(self, step):
        return {"step": step, "vehicles": []}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "car_exit": -1,
            "truck_exit": -1,
            "queued": 1,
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
            self.assertIn(b"loop_frame", before)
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

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("loop_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Reserve",
                "Queue",
                "Release",
                "Exits",
                "Final",
            ):
                self.assertIsNotNone(_label(label))
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "loop", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("reserve", "queue", "release", "exits"):
                log.emit(
                    run_id=run,
                    demo="loop",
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
            self.assertLess(message.index("reserve"), message.index("queue"))
            self.assertLess(message.index("release"), message.index("exits"))
            self.assertEqual(
                safe_fields(
                    {"phase": "secret", "queued": -1, "car_exit": -1, "step": 1.2}
                ),
                {"car_exit": -1},
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
