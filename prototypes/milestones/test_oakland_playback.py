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
from oakland_playback import Playback
from oakland_telemetry import safe_fields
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
        return {"scenario": "oakland_connections"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step, index, fault):
        return {
            "phase": "final" if step == self.end else "motion",
            "index": index,
            "fault": fault,
            "east": "deck",
            "east_held": 3,
            "yielding": 2,
            "east_delay": 129,
            "west_delay": 46,
            "west_held": 1,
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
            self.assertIn(b"oakland_frame", before)
            rows = [json.loads(line) for line in before.splitlines()]
            turns = [row for row in rows if row["event"] == "oakland_frame"]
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
            self.assertIn("oakland_verified=1", message)
            self.assertIn("oakland_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("oakland_step=2", " ".join(reader.poll()))
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            for bad in (
                {"passed": True, "matched": True, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(bad)
            p.close()

    def test_selection_audit_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            self.assertEqual((p.index, p.fault), (4, False))
            p.seek(5)
            run = p.trace.run_id
            assert p.trace.turn_path is not None
            before = p.trace.turn_path.read_bytes()
            for index in range(16):
                p.play()
                p.select(index)
                self.assertEqual((p.step, p.index, p.running), (5, index, False))
            for fault in (True, False):
                p.play()
                p.audit(fault)
                self.assertEqual((p.step, p.fault, p.running), (5, fault, False))
            self.assertEqual(p.trace.run_id, run)
            self.assertEqual(p.trace.turn_path.read_bytes(), before)
            p.seek(p.end)
            p.play()
            self.assertEqual((p.index, p.fault), (15, False))
            self.assertNotEqual(p.trace.run_id, run)
            for bad in (-1, 16, True, None, "1"):
                with self.assertRaises(ValueError):
                    p.select(bad)
            for bad in (0, 1, None, "true"):
                with self.assertRaises(ValueError):
                    p.audit(bad)
            p.close()

    def test_closed_fields(self):
        self.assertEqual(safe_fields({"phase": "plaza"}), {"phase": "plaza"})
        self.assertEqual(safe_fields({"phase": "street"}), {})
        self.assertEqual(
            safe_fields({"index": 15, "fault": True, "east": "ramp"}),
            {"index": 15, "fault": 1, "east": "ramp"},
        )
        for key, value in (
            ("id", "vehicle_bad"),
            ("id", None),
            ("phase", "secret"),
            ("direction", "north"),
            ("segment", "secret"),
            ("index", 16),
            ("fault", 2),
            ("step", -1),
            ("step", 1.2),
            ("step", float("nan")),
            ("secret", 1),
            ("step", 1_000_000_001),
        ):
            self.assertEqual(safe_fields({key: value}), {})

    def test_safe_checkpoints_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("oakland_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Exit 1",
                "Exit 2",
                "Exit 3",
                "Entry 1",
                "Entry 2",
                "Entry 3",
                "Test gaps",
                "Restore",
                "Entry",
                "Plaza",
                "Meter",
                "Bypass",
                "Yield",
                "Merge",
                "L_E1",
                "L_E2",
                "L_E3",
                "L_E4",
                "L_E5",
                "L_W1",
                "L_W2",
                "L_W3",
                "L_W4",
                "L_W5",
                "Deck",
                "Claim",
                "Crossing",
                "Receiving",
                "Queue",
                "Release",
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
                    _action(app, "oakland", SimpleNamespace(num=1), "main", 2, 2, 1),
                    _label(label),
                )
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "oakland", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("exit_1", "entry_2", "entry", "plaza"):
                log.emit(
                    run_id=run,
                    demo="oakland",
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
            self.assertIn("west_delay=46", message)
            self.assertIn("east_delay=129", message)
            self.assertIn("yielding=2", message)
            self.assertLess(message.index("exit_1"), message.index("entry_2"))
            self.assertLess(
                message.index("entry", message.index("entry_2")),
                message.index("plaza"),
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
