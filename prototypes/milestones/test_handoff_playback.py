"""Mock-study playback navigation and diagnostic contract tests."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from demo_clicks import _action, _label, _snapshot
from handoff_playback import Playback
from handoff_telemetry import safe_fields
from playtest_events import PlaytestReader


class Study:
    seed = 42
    end = 12
    holds: ClassVar = {
        "reserve": 2,
        "queue": 3,
        "before": 4,
        "transfer": 5,
        "receive": 6,
        "release": 9,
        "exit": 10,
        "final": 12,
    }

    def setup(self):
        return {"scenario": "queued_merge"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step):
        return {
            "phase": "final" if step == self.end else "motion",
            "owner": -1,
            "x": -1.5,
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
            self.assertIn(b"loop_frame", before)
            rows = [json.loads(line) for line in before.splitlines()]
            turns = [row for row in rows if row["event"] == "loop_frame"]
            self.assertEqual([row["tick"] for row in turns], list(range(13)))
            self.assertEqual(
                [row["state"]["sample"]["marker"] for row in turns],
                list(range(13)),
            )
            p.speed = 4
            for hold in (2, 3, 4, 5, 6, 9, 10, 12):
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
            self.assertIn("handoff_verified=1", message)
            self.assertIn("handoff_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("handoff_step=2", " ".join(reader.poll()))
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            for bad in (
                {"passed": True, "matched": True, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(bad)
            p.close()

    def test_closed_fields(self):
        self.assertEqual(safe_fields({"held": 8}), {"held": 8})
        self.assertEqual(safe_fields({"held": 12}), {"held": 12})
        self.assertEqual(
            safe_fields(
                {
                    "owner": -1,
                    "x": -1.5,
                    "executor": 1,
                    "phase": "reserve",
                    "secret": "omit",
                    "tick": -1,
                }
            ),
            {"owner": -1, "x": -1.5, "executor": 1, "phase": "reserve"},
        )
        for key, value in (
            ("x", "secret"),
            ("phase", "secret"),
            ("x", float("nan")),
            ("owner", -2),
            ("owner", 2),
            ("executor", True),
            ("x", float("inf")),
        ):
            self.assertEqual(safe_fields({key: value}), {})

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("handoff_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Before",
                "Transfer",
                "Receive",
                "Queue",
                "Reserve",
                "Release",
                "Exit",
                "Check replay",
                "Final",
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
                    _action(app, "handoff", SimpleNamespace(num=1), "main", 2, 2, 1),
                    _label(label),
                )
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "handoff", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("before", "transfer", "receive", "exit"):
                log.emit(
                    run_id=run,
                    demo="handoff",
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
                message.index("before"),
                message.index("transfer", message.index("before")),
            )
            self.assertLess(message.index("receive"), message.index("exit"))
            self.assertEqual(
                safe_fields(
                    {"phase": "secret", "requested": -1, "owner": -1, "step": 1.2}
                ),
                {"owner": -1},
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
