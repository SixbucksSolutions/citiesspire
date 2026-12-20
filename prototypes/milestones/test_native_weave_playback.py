"""Native case-switch lifecycle, immutable turns and safe diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from native_weave_playback import Playback
from native_weave_telemetry import safe_fields
from playtest_events import PlaytestReader


class Study:
    seed = 42
    case = "pass"
    end = 12

    @property
    def event(self):
        return "pass_frame" if self.case == "pass" else "weave_frame"

    @property
    def holds(self):
        return {"start": 0, "merge": 2, "final": self.end}

    def select(self, case):
        self.case = case

    def setup(self):
        return {"scenario": "passing_lane" if self.case == "pass" else "exit_weave"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step):
        return {
            "case": self.case,
            "phase": "motion",
            "saved": -1,
            "left_held": 6,
            "secret": "omit",
        }


class PlaybackTests(unittest.TestCase):
    def test_switch_frames_and_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            first = p.trace
            assert first.turn_path is not None
            initial = first.turn_path.read_bytes()
            self.assertIn(b"pass_frame", initial)
            p.speed = 4
            p.play()
            p.advance()
            self.assertEqual(p.step, 2)
            self.assertFalse(p.running)
            p.seek(100)
            self.assertEqual(p.step, 12)
            self.assertEqual(first.turn_path.read_bytes(), initial)
            with self.assertRaises(ValueError):
                p.seek(True)
            for bad in (None, True, "secret"):
                with self.assertRaises(ValueError):
                    p.select(bad)
            self.assertFalse(first.closed)
            p.select("weave")
            self.assertTrue(first.closed)
            self.assertEqual(first.session_id, p.trace.session_id)
            self.assertNotEqual(first.run_id, p.trace.run_id)
            self.assertEqual(p.step, 0)
            self.assertFalse(p.running)
            assert p.trace.turn_path is not None
            rows = [
                json.loads(line) for line in p.trace.turn_path.read_bytes().splitlines()
            ]
            self.assertEqual(
                [row["tick"] for row in rows if row["event"] == "weave_frame"],
                list(range(13)),
            )
            p.seek(12)
            old = p.trace.run_id
            p.play()
            self.assertTrue(p.running)
            self.assertNotEqual(old, p.trace.run_id)
            p.close()

    def test_proof_and_clicks(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            reader = PlaytestReader(Path(directory), p.trace.session_id)
            self.assertIn("native_weave_step=0", " ".join(reader.poll()))
            trace = p.trace
            p.verified({"passed": True, "matched": 13, "total": 13})
            self.assertIn("native_weave_verified=1", " ".join(reader.poll()))
            self.assertIs(p.trace, trace)
            self.assertFalse(trace.closed)
            for result in (
                {"passed": 1, "matched": 1, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(result)
            run, state = _snapshot(SimpleNamespace(p=p), "native_weave", trace.run_id)
            log = ClickLog(Path(directory), trace.session_id)
            for label in (
                "Pass",
                "Weave",
                "Merge",
                "Reserve",
                "Release",
                "Overtake",
                "Brake",
                "Gap",
                "Cutoff",
                "Fork",
                "Final",
                "Check replay",
            ):
                action = _label(label)
                self.assertIsNotNone(action, label)
                assert action is not None
                log.emit(
                    run_id=run,
                    demo="native_weave",
                    surface="main",
                    button=1,
                    x=1,
                    y=1,
                    action=action,
                    state=state,
                )
            self.assertTrue(ClickReader(Path(directory), trace.session_id).poll())
            self.assertNotIn("secret", state)
            p.close()

    def test_closed_vocabulary(self):
        self.assertEqual(
            safe_fields({"saved": -1, "left_held": 6, "right_lane": 3}),
            {"saved": -1, "left_held": 6, "right_lane": 3},
        )
        for key, value in (
            ("case", "secret"),
            ("left_held", 3),
            ("right_lane", 4),
            ("gap", float("nan")),
            ("step", -1),
            ("secret", 1),
        ):
            self.assertEqual(safe_fields({key: value}), {})


if __name__ == "__main__":
    unittest.main()
