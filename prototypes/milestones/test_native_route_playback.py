"""Native route-switch lifecycle, immutable turns and safe diagnostics."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from native_route_playback import Playback
from native_route_telemetry import safe_fields
from playtest_events import PlaytestReader


class Study:
    seed = 42
    mode = "detour"
    late = True
    end = 12
    event = "diversion_frame"

    @property
    def holds(self):
        return {"start": 0, "report": 2, "final": self.end}

    def select(self, mode, late):
        self.mode, self.late = mode, late

    def setup(self):
        return {"scenario": "route_choice"}

    def sample(self, step):
        return {"step": step, "vehicles": [], "marker": step}

    def payload(self, step):
        return {
            "mode": self.mode,
            "late": self.late,
            "phase": "motion",
            "warn_tick": -1 if self.mode == "original" else 32 if self.late else 28,
            "secret": "omit",
        }


class PlaybackTests(unittest.TestCase):
    def test_switch_frames_and_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            first = p.trace
            assert first.turn_path is not None
            initial = first.turn_path.read_bytes()
            self.assertIn(b"diversion_frame", initial)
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
                    p.select(bad, True)
            for bad in (None, 1, "late"):
                with self.assertRaises(ValueError):
                    p.select("detour", bad)
            self.assertFalse(first.closed)
            p.select("isolated", False)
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
                [row["tick"] for row in rows if row["event"] == "diversion_frame"],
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
            self.assertIn("native_route_step=0", " ".join(reader.poll()))
            trace = p.trace
            p.verified({"passed": True, "matched": 13, "total": 13})
            self.assertIn("native_route_verified=1", " ".join(reader.poll()))
            self.assertIs(p.trace, trace)
            self.assertFalse(trace.closed)
            for result in (
                {"passed": 1, "matched": 1, "total": 1},
                {"passed": True, "matched": 2, "total": 1},
            ):
                with self.assertRaises(ValueError):
                    p.verified(result)
            run, state = _snapshot(SimpleNamespace(p=p), "native_route", trace.run_id)
            log = ClickLog(Path(directory), trace.session_id)
            for label in (
                "Original",
                "Close turn",
                "Close both",
                "Early 28",
                "Late 32",
                "Report",
                "Approach",
                "Closure",
                "Decision",
                "Branch",
                "Waiting",
                "Release",
                "Final",
                "Check replay",
            ):
                action = _label(label)
                self.assertIsNotNone(action, label)
                assert action is not None
                log.emit(
                    run_id=run,
                    demo="native_route",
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

    def test_all_selections_preserve_prior_turns(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Playback(Study(), directory)
            session = p.trace.session_id
            recordings = []
            for mode in ("original", "detour", "isolated"):
                for late in (False, True):
                    previous = p.trace
                    assert previous.turn_path is not None
                    recordings.append(
                        (previous.turn_path, previous.turn_path.read_bytes())
                    )
                    p.select(mode, late)
                    self.assertTrue(previous.closed)
                    self.assertEqual(p.trace.session_id, session)
                    self.assertNotEqual(p.trace.run_id, previous.run_id)
                    payload = p.payload()["native_route"]
                    self.assertEqual(payload["mode"], mode)
                    self.assertEqual(payload["late"], int(late))
                    self.assertEqual(
                        payload["warn_tick"],
                        -1 if mode == "original" else 32 if late else 28,
                    )
                    p.seek(2)
                    p.verified({"passed": True, "matched": 13, "total": 13})
                    for path, original in recordings:
                        self.assertEqual(path.read_bytes(), original)
            p.close()

    def test_closed_vocabulary(self):
        self.assertEqual(
            safe_fields({"warn_tick": -1, "city_tick": 29, "late": True}),
            {"warn_tick": -1, "city_tick": 29, "late": 1},
        )
        for key, value in (
            ("mode", "secret"),
            ("phase", "secret"),
            ("route", "secret"),
            ("decision", -2),
            ("first_report", True),
            ("warn_tick", float("nan")),
            ("step", -1),
            ("secret", 1),
        ):
            self.assertEqual(safe_fields({key: value}), {})


if __name__ == "__main__":
    unittest.main()
