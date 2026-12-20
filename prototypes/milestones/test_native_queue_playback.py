"""Mock-study playback navigation and diagnostic contract tests."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from native_queue_demo import NativeQueueWindow
from native_queue_playback import Playback
from native_queue_telemetry import safe_fields
from playtest_events import PlaytestReader


class ReplayFailureTests(unittest.TestCase):
    def test_failed_native_process_replaces_previous_success(self):
        for error in (
            subprocess.TimeoutExpired("traffic-case", 60),
            subprocess.CalledProcessError(1, "traffic-case"),
            FileNotFoundError("missing recording"),
            ValueError("invalid reference"),
        ):
            with self.subTest(error=type(error).__name__):
                app = NativeQueueWindow.__new__(NativeQueueWindow)
                app.timer = None
                app.proof = {"passed": True}
                app.study = Mock(records=[{}, {}])
                app.study.verify.side_effect = error
                app.p = Mock(
                    trace=SimpleNamespace(turn_error=None, turn_path="turns.jsonl")
                )
                app.draw = Mock()
                app.check()
                self.assertFalse(app.p.running)
                self.assertEqual(
                    app.proof,
                    {"matched": 0, "total": 2, "passed": False, "unavailable": True},
                )
                app.p.verified.assert_called_once_with(app.proof)
                app.draw.assert_called_once()


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {
        "approach": 2,
        "queue": 2,
        "gate": 5,
        "exit": 9,
        "horizon": 10,
        "final": 12,
    }
    records: ClassVar = [
        {"tick": tick, "state": {"vehicles": [], "counters": {"marker": tick}}}
        for tick in range(1, 13)
    ]

    def setup(self):
        return {"scenario": "exit_weave"}

    def sample(self, step):
        return {"step": step, "vehicles": []}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "front": -1,
            "road": "us101",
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
            self.assertIn(b"tick_snapshot", before)
            rows = [json.loads(line) for line in before.splitlines()]
            turns = [row for row in rows if row["event"] == "tick_snapshot"]
            self.assertEqual([row["tick"] for row in turns], list(range(1, 13)))
            self.assertEqual(
                [row["state"]["counters"]["marker"] for row in turns],
                list(range(1, 13)),
            )
            self.assertTrue(all(row["substep"] == 12 for row in turns))
            p.speed = 4
            for hold in (2, 5, 9, 10, 12):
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
            self.assertIn("native_queue_verified=1", message)
            self.assertIn("native_queue_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("native_queue_step=2", " ".join(reader.poll()))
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
                    "front": -1,
                    "road": "us101",
                    "vehicle_speed": 12,
                    "phase": "queue",
                    "secret": "omit",
                    "tick": -1,
                }
            ),
            {"front": -1, "road": "us101", "vehicle_speed": 12, "phase": "queue"},
        )
        for key, value in (
            ("road", "secret"),
            ("phase", "secret"),
            ("vehicle_speed", float("nan")),
            ("front", -2),
        ):
            self.assertEqual(safe_fields({key: value}), {})

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("native_queue_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Approach",
                "Queue",
                "Gate",
                "Exit",
                "Tick 60",
                "Check replay",
                "Final",
            ):
                self.assertIsNotNone(_label(label))
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "native_queue", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("approach", "queue", "gate", "exit"):
                log.emit(
                    run_id=run,
                    demo="native_queue",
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
            self.assertLess(
                message.index("approach"),
                message.index("queue", message.index("approach")),
            )
            self.assertLess(message.index("gate"), message.index("exit"))
            self.assertEqual(
                safe_fields(
                    {"phase": "secret", "requested": -1, "front": -1, "step": 1.2}
                ),
                {"front": -1},
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
