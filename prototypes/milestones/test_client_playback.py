"""Mock-study playback navigation and diagnostic contract tests."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from client_playback import Playback
from client_telemetry import safe_fields
from demo_clicks import _action, _label, _snapshot
from playtest_events import PlaytestReader


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {
        "deck": 2,
        "claim": 3,
        "crossing": 4,
        "receiving": 6,
        "queue": 8,
        "release": 9,
        "final": 12,
    }

    def setup(self):
        return {"scenario": "client_replay"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "case": "bridge",
            "ids": 2,
            "queries": 3,
            "east_queued": 1,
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
            self.assertIn(b"client_frame", before)
            rows = [json.loads(line) for line in before.splitlines()]
            turns = [row for row in rows if row["event"] == "client_frame"]
            self.assertEqual([row["tick"] for row in turns], list(range(13)))
            self.assertEqual(
                [row["state"]["sample"]["marker"] for row in turns],
                list(range(13)),
            )
            p.speed = 4
            for hold in (2, 3, 4, 6, 8, 9, 12):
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
            self.assertIn("client_verified=1", message)
            self.assertIn("client_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("client_step=2", " ".join(reader.poll()))
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            for bad in (
                {"passed": True, "matched": True, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(bad)
            p.close()

    def test_camera_and_fault_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            reader.poll()
            p.seek(5)
            p.play()
            p.move_camera("follow")
            self.assertEqual(p.step, 5)
            self.assertFalse(p.running)
            self.assertIn("client_camera=follow", " ".join(reader.poll()))
            p.verified(
                {
                    "passed": False,
                    "matched": 5,
                    "total": 13,
                    "detected": True,
                    "first": {
                        "tick": 7,
                        "step": 7,
                        "field": "private arbitrary text",
                        "case": "bridge",
                    },
                }
            )
            message = " ".join(reader.poll())
            self.assertIn("client_detected=1", message)
            self.assertIn("client_fault_tick=7", message)
            self.assertNotIn("private", message)
            for bad in ("north", None, 1):
                with self.assertRaises(ValueError):
                    p.move_camera(bad)
            p.close()

    def test_closed_fields(self):
        for key, value in (
            ("case", "secret"),
            ("camera", "secret"),
            ("fault_tick", -1),
            ("detected", 2),
            ("step", 1.2),
            ("field", "secret"),
        ):
            self.assertEqual(safe_fields({key: value}), {})

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("client_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Run start",
                "Merge",
                "Pass",
                "Detour",
                "No route",
                "Two-way",
                "Final",
                "Overview",
                "Follow",
                "Inject fault",
                "Restore",
                "Check replay",
            ):
                self.assertIsNotNone(_label(label))
                view = Mock()
                view.find_overlapping.return_value = [1]
                view.type.return_value = "text"
                view.itemcget.return_value = label
                app = SimpleNamespace(
                    buttons=[(0, 0, 100, 30, lambda: None)], view=view
                )
                self.assertEqual(
                    _action(app, "client", SimpleNamespace(num=1), "main", 2, 2, 1),
                    _label(label),
                )
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "client", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("merge", "pass", "inject_fault", "restore"):
                log.emit(
                    run_id=run,
                    demo="client",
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
            self.assertLess(message.index("merge"), message.index("pass"))
            self.assertLess(message.index("inject_fault"), message.index("restore"))
            p.close()


if __name__ == "__main__":
    unittest.main()
