"""Static report navigation and bounded telemetry without opening windows."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from click_labels import DEMO_NAMES, LABELS
from demo_clicks import _snapshot
from intake_demo import IntakeWindow
from intake_playback import Playback
from intake_telemetry import safe_fields
from playtest_events import PlaytestReader


class IntakeTests(unittest.TestCase):
    def test_navigation_without_simulated_turns(self):
        with TemporaryDirectory() as directory:
            p = Playback(directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            reader.poll()
            for case in ("queue", "merge", "lane_choice", "diversion"):
                for proof in ("inspect", "check", "bad", "restore", "page"):
                    p.show(case, proof, {"matched": 4, "state_matched": True})
                    message = " ".join(reader.poll())
                    self.assertIn(f"intake_case={case}", message)
                    self.assertIn(f"intake_proof={proof}", message)
            p.close()
            self.assertIsNone(p.trace.turn_path)
            assert p.trace.path is not None
            rows = [json.loads(s) for s in p.trace.path.read_text().splitlines()]
            self.assertEqual(rows[0]["scenario"], "native_inputs")

    def test_closed_payload_and_click_snapshot(self):
        self.assertEqual(DEMO_NAMES["IntakeWindow"], "intake")
        self.assertEqual(LABELS["Check IDs"], "check_ids")
        self.assertEqual(
            safe_fields({"matched": True, "page": -1, "id": "private", "passed": True}),
            {"passed": True},
        )
        with TemporaryDirectory() as directory:
            p = Playback(directory)
            p.show("queue", "check", {"matched": 3, "total": 3, "id": "private"})
            _, state = _snapshot(SimpleNamespace(p=p), "intake", p.trace.run_id)
            self.assertEqual(state["matched"], 3)
            self.assertNotIn("id", state)
            with self.assertRaises(ValueError):
                p.show("unknown", "inspect", {})
            p.close()

    def test_bad_copy_and_restore_keep_original(self):
        window = IntakeWindow.__new__(IntakeWindow)
        window.study = Mock()
        window.study.reject.return_value = True
        window.p = Mock(case="queue")
        window.page = 0
        window.checked = False
        window.rejected = None
        report = {"requests": [{"id": "original"}] * 9, "matched": 9}
        window.reports = {"queue": report}
        window.draw = Mock()
        window.present("queue", "bad")
        window.study.reject.assert_called_once_with("queue")
        self.assertTrue(window.rejected)
        self.assertEqual(report["requests"][0]["id"], "original")
        window.present("queue", "check")
        self.assertTrue(window.checked)
        window.turn_page(1)
        self.assertEqual(window.page, 1)
        window.present("queue", "restore")
        self.assertEqual(window.page, 0)
        self.assertFalse(window.checked)
        self.assertIsNone(window.rejected)


if __name__ == "__main__":
    unittest.main()
