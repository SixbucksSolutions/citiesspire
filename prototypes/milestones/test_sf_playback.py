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
from playtest_events import PlaytestReader
from sf_playback import Playback
from sf_telemetry import safe_fields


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
        return {"scenario": "sf_connections"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step, index, fault):
        return {
            "phase": "final" if step == self.end else "motion",
            "index": index,
            "fault": fault,
            "east": "deck",
            "east_held": 3,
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
            self.assertIn(b"sf_frame", before)
            rows = [json.loads(line) for line in before.splitlines()]
            turns = [row for row in rows if row["event"] == "sf_frame"]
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
            self.assertIn("sf_verified=1", message)
            self.assertIn("sf_passed=1", message)
            self.assertIn("complete", message)
            self.assertEqual(p.trace.run_id, original)
            self.assertFalse(p.trace.closed)
            p.seek(2)
            self.assertIn("sf_step=2", " ".join(reader.poll()))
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
            self.assertEqual((p.index, p.fault), (0, False))
            p.seek(5)
            run = p.trace.run_id
            assert p.trace.turn_path is not None
            before = p.trace.turn_path.read_bytes()
            for index in range(12):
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
            self.assertEqual((p.index, p.fault), (11, False))
            self.assertNotEqual(p.trace.run_id, run)
            for bad in (-1, 12, True, None, "1"):
                with self.assertRaises(ValueError):
                    p.select(bad)
            for bad in (0, 1, None, "true"):
                with self.assertRaises(ValueError):
                    p.audit(bad)
            p.close()

    def test_closed_fields(self):
        self.assertEqual(
            safe_fields({"index": 11, "fault": True, "east": "ramp"}),
            {"index": 11, "fault": 1, "east": "ramp"},
        )
        for key, value in (
            ("id", "vehicle_bad"),
            ("id", None),
            ("phase", "secret"),
            ("direction", "north"),
            ("segment", "secret"),
            ("index", 12),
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
            self.assertIn("sf_step=0", " ".join(reader.poll()))
            for label in (
                "Play",
                "Pause",
                "Replay",
                "1×",
                "2×",
                "4×",
                "Start",
                "Essex entry",
                "Fremont exit",
                "Test gaps",
                "Restore",
                "Entry",
                "Street",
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
                    _action(app, "sf", SimpleNamespace(num=1), "main", 2, 2, 1),
                    _label(label),
                )
            p.seek(12)
            self.assertIn("complete", " ".join(reader.poll()))
            run, state = _snapshot(SimpleNamespace(p=p), "sf", p.trace.run_id)
            self.assertNotIn("secret", state)
            log = ClickLog(Path(directory), p.trace.session_id)
            for action in ("essex_entry", "fremont_exit", "entry", "street"):
                log.emit(
                    run_id=run,
                    demo="sf",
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
            self.assertLess(message.index("essex_entry"), message.index("fremont_exit"))
            self.assertLess(
                message.index("entry", message.index("fremont_exit")),
                message.index("street"),
            )
            p.close()


if __name__ == "__main__":
    unittest.main()
