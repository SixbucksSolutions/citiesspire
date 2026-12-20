"""Camera independence, full recording and safe checkpoint evidence."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from east_playback import Playback
from east_study import Study
from east_telemetry import safe_fields
from playtest_events import PlaytestReader


class PlaybackTests(unittest.TestCase):
    def test_complete_recording_ignores_camera_and_navigation(self):
        study = Study()
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(study, directory)
            path = p.trace.turn_path
            self.assertIsNotNone(path)
            assert path is not None
            expected = b"".join(study.turns())
            self.assertEqual(path.read_bytes(), expected)
            run = p.trace.run_id
            p.toggle()
            sequence = p.trace.sequence
            p.look("deck")
            p.follow(1)
            self.assertTrue(p.running)
            self.assertEqual(p.step, 0)
            self.assertEqual(p.trace.sequence, sequence)
            for hold in study.holds:
                p.seek(p.end, guided=True)
                self.assertEqual(p.step, hold)
                self.assertFalse(p.running)
            p.seek(0)
            p.look("overview")
            p.seek(p.end)
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(p.trace.run_id, run)
            p.checked({"passed": True, "matched": 9, "total": 9})
            self.assertEqual(p.trace.run_id, run)
            p.toggle()
            self.assertEqual(p.step, 0)
            self.assertNotEqual(p.trace.run_id, run)
            p.close()

    def test_checkpoints_and_final_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            self.assertEqual(_label("Exit"), "exit")
            self.assertEqual(p.payload()["east"]["segment"], "pending")
            self.assertEqual(p.payload()["east"]["other_segment"], "approach")
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            reader.poll()
            p.seek(p.study.holds[2])
            payload = p.payload()["east"]
            self.assertIn("id", payload)
            self.assertIn("other_id", payload)
            self.assertEqual(payload["segment"], "deck")
            self.assertIn("east_camera=follow", " ".join(reader.poll()))
            p.seek(p.end)
            p.look("receiving")
            p.close()
            run, state = _snapshot(
                SimpleNamespace(p=p, speed=4), "east", p.trace.run_id
            )
            self.assertEqual(state["speed"], 4)
            log = ClickLog(Path(directory), p.trace.session_id)
            log.emit(
                run_id=run,
                demo="east",
                surface="main",
                button=1,
                x=1,
                y=1,
                action="receiving",
                state=state,
            )
            self.assertIn(
                "camera=receiving",
                " ".join(ClickReader(Path(directory), p.trace.session_id).poll()),
            )

    def test_closed_state_and_invalid_navigation(self):
        self.assertEqual(
            safe_fields(
                {"camera": "unsafe", "id": "unsafe", "x": float("nan"), "secret": 1}
            ),
            {},
        )
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            for operation in (
                lambda: p.seek(True),
                lambda: p.follow(True),
                lambda: p.follow(2),
                lambda: p.look("unknown"),
            ):
                with self.assertRaises(ValueError):
                    operation()
            p.close()


if __name__ == "__main__":
    unittest.main()
