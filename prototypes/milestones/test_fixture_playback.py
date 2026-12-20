"""Isolated dashboard diagnostics, without GUI, simulation or owner notices."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from click_labels import DEMO_NAMES, LABELS
from click_trace import ClickLog, ClickReader
from demo_clicks import _snapshot
from fixture_playback import Playback
from fixture_telemetry import safe_fields
from playtest_events import PlaytestReader


class PlaybackTests(unittest.TestCase):
    def test_reports_are_distinct_and_do_not_export_turns(self):
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertEqual(reader.poll(), [])
            for case in ("queue", "merge", "lane_choice", "diversion"):
                for proof in ("inspect", "replay", "change", "restore"):
                    p.show(case, proof, {"records": 100, "passed": True})
                    message = " ".join(reader.poll())
                    self.assertIn(
                        "paused" if proof == "inspect" else "complete", message
                    )
                    self.assertIn(f"fixtures_case={case}", message)
                    self.assertIn(f"fixtures_proof={proof}", message)
            p.close()
            p.close()
            self.assertTrue(p.trace.closed)
            self.assertIsNone(p.trace.turn_path)
            assert p.trace.path is not None
            rows = [json.loads(line) for line in p.trace.path.read_text().splitlines()]
            self.assertEqual(rows[0]["scenario"], "portable_fixtures")
            self.assertEqual(rows[-1]["reason"], "window_close")

    def test_click_reports_use_closed_state_and_exact_labels(self):
        self.assertEqual(DEMO_NAMES["FixtureWindow"], "fixtures")
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            p.show("merge", "change", {"changed": True, "first_record": 3})
            run, state = _snapshot(SimpleNamespace(p=p), "fixtures", p.trace.run_id)
            log = ClickLog(Path(directory), p.trace.session_id)
            for label in (
                "Queue",
                "Merge",
                "Lane choice",
                "Diversion",
                "Replay twice",
                "Change input",
                "Restore",
            ):
                log.emit(
                    run_id=run,
                    demo="fixtures",
                    surface="main",
                    button=1,
                    x=10,
                    y=10,
                    action=LABELS[label],
                    state=state,
                )
            messages = " ".join(ClickReader(Path(directory), p.trace.session_id).poll())
            self.assertIn("changed=True", messages)
            self.assertIn("proof=change", messages)
            self.assertEqual(len(log.path.read_text().splitlines()), 7)
            p.close()

    def test_closed_bounded_fields_and_invalid_navigation(self):
        self.assertEqual(
            safe_fields(
                {
                    "passed": True,
                    "changed": False,
                    "matched": 2,
                    "total": True,
                    "records": -1,
                    "runs": 10**100,
                    "before_value": "private",
                    "unknown": 3,
                }
            ),
            {"passed": True, "changed": False, "matched": 2},
        )
        with TemporaryDirectory() as directory:
            p = Playback(directory=directory)
            for case, proof in (
                ("other", "inspect"),
                (True, "inspect"),
                ("queue", "fault"),
                ("queue", True),
            ):
                with self.assertRaises(ValueError):
                    # Deliberately exercise rejection of runtime values from outside Python.
                    p.show(case, proof, {})  # pyright: ignore[reportArgumentType]
            self.assertEqual(p.case, "queue")
            p.show("merge", "change", {"case": "queue", "proof": "replay"})
            self.assertEqual(p.payload()["fixtures"]["case"], "merge")
            self.assertEqual(p.payload()["fixtures"]["proof"], "change")
            p.close()


if __name__ == "__main__":
    unittest.main()
