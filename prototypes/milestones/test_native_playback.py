"""Isolated native reports preserve the actual accepted canonical recording."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from choice_study import Study
from click_labels import DEMO_NAMES, LABELS
from click_trace import ClickLog, ClickReader
from demo_clicks import _snapshot
from native_playback import Playback
from native_telemetry import safe_fields
from playtest_events import PlaytestReader


class PlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = Study()

    def study(self):
        return SimpleNamespace(reference=self.reference, seed=self.reference.seed)

    def test_reference_recording_and_reports_are_separate(self):
        with TemporaryDirectory() as directory:
            p = Playback(self.study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            expected = b"".join(self.reference.turns())
            self.assertIsNotNone(p.trace.turn_path)
            assert p.trace.turn_path is not None
            self.assertEqual(p.trace.turn_path.read_bytes(), expected)
            self.assertEqual(reader.poll(), [])
            for proof in ("inspect", "compare", "fault", "benchmark"):
                p.show(
                    "rust", 190, proof, {"leader": None, "queries": 42, "passed": True}
                )
                message = " ".join(reader.poll())
                self.assertIn("paused" if proof == "inspect" else "complete", message)
                self.assertIn("native_backend=rust", message)
                self.assertIn("native_leader=None", message)
            p.show("python", 0, "inspect", {})
            p.close()
            p.close()
            self.assertTrue(p.trace.closed)
            self.assertEqual(p.trace.turn_path.read_bytes(), expected)
            assert p.trace.path is not None
            rows = [json.loads(line) for line in p.trace.path.read_text().splitlines()]
            self.assertEqual(rows[-1]["reason"], "window_close")

    def test_click_state_and_controls(self):
        self.assertEqual(DEMO_NAMES["NativeWindow"], "native")
        for label in (
            "Python",
            "Rust",
            "Behind truck",
            "Two lanes",
            "Open lane",
            "Compare",
            "Inject mismatch",
            "Restore",
            "Benchmark",
        ):
            self.assertIn(label, LABELS)
        with TemporaryDirectory() as directory:
            p = Playback(self.study(), directory)
            p.show(
                "python",
                190,
                "fault",
                {
                    "probe_slot": 0,
                    "lane": 1,
                    "leader": None,
                    "fault_step": 190,
                    "detected": True,
                    "python_us": 123,
                    "rust_us": 456,
                },
            )
            run, state = _snapshot(SimpleNamespace(p=p), "native", p.trace.run_id)
            log = ClickLog(Path(directory), p.trace.session_id)
            for label in (
                "Python",
                "Rust",
                "Behind truck",
                "Two lanes",
                "Open lane",
                "Compare",
                "Inject mismatch",
                "Restore",
                "Benchmark",
            ):
                log.emit(
                    run_id=run,
                    demo="native",
                    surface="main",
                    button=1,
                    x=10,
                    y=10,
                    action=LABELS[label],
                    state=state,
                )
            messages = ClickReader(Path(directory), p.trace.session_id).poll()
            p.close()
            self.assertEqual(len(log.path.read_text().splitlines()), 9)
            self.assertTrue(messages)
            self.assertIn("detected=True", " ".join(messages))
            p.close()

    def test_closed_bounded_fields_and_invalid_navigation(self):
        self.assertEqual(
            safe_fields(
                {
                    "leader": None,
                    "passed": True,
                    "queries": -1,
                    "rust_us": 10**100,
                    "backend": "secret",
                    "payload": "secret",
                    "lane": True,
                }
            ),
            {"leader": None, "passed": True},
        )
        with TemporaryDirectory() as directory:
            p = Playback(self.study(), directory)
            for args in (
                ("other", 0, "inspect"),
                ("python", True, "inspect"),
                ("python", -1, "inspect"),
                ("python", 0, "other"),
            ):
                with self.assertRaises(ValueError):
                    p.show(*args, {})
            self.assertEqual(p.step, 0)
            p.close()


if __name__ == "__main__":
    unittest.main()
