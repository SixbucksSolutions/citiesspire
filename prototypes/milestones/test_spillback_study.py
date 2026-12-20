"""The native receiver, synchronized window and recorded evidence agree."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from spillback_demo import BEND_LENGTH, Playback, SpillbackWindow, ramp_drop
from spillback_study import Study, pair_setup
from spillback_telemetry import LABELS, safe_fields
from turn_export import records


class SpillbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.study = Study(directory=Path(tmp.name))

    def test_only_gate_command_changes(self):
        s = self.study
        self.assertEqual(s.checks["open"]["matched"], 939)
        self.assertEqual(s.checks["held"]["matched"], 1135)
        config = s.setup()
        self.assertEqual(config["variants"]["held"]["release"], 980)
        self.assertEqual(config["variants"]["open"]["release"], 0)
        config["inputs"]["receiver"]["release"] = 0
        for key in ("layout", "demand", "inputs"):
            other = deepcopy(config)
            other[key] = []
            with self.assertRaises((ValueError, TypeError)):
                pair_setup(config, other)
        self.assertEqual(s.totals["open"]["travel"], 5140)
        self.assertEqual(s.delay, 1739)
        self.assertIsNone(s.sample(939)["open"])
        self.assertEqual(s.at("open", s.end)["counts"]["completed"], 10)
        a, b = (s.rows[mode][-1]["outcomes"] for mode in ("open", "held"))
        for request, left, right in zip(config["demand"], a, b, strict=True):
            self.assertEqual(left["id"], right["id"])
            self.assertEqual(request["id"], left["id"])
            self.assertEqual(left["travel"] == right["travel"], request["lane"] == 1)

    def test_receiver_and_admission_are_different_stops(self):
        s = self.study
        self.assertEqual(
            s.holds,
            {
                "deck": 136,
                "stopped": 424,
                "full": 738,
                "peak_queue": 869,
                "release": 980,
                "space": 994,
                "last_entry": 1031,
                "final": 1134,
            },
        )
        self.assertEqual(s.payload(424)["leader"], 0)
        self.assertEqual(s.payload(738)["deck_queue"], 0)
        self.assertEqual(s.payload(869)["deck_queue"], 3)
        self.assertEqual(s.payload(980)["free"], 0)
        self.assertEqual(s.payload(994)["free"], 1)
        self.assertTrue(all(not s.payload(i)["entered"] for i in range(980, 998)))
        self.assertEqual(s.at("held", 998)["receiver"]["entered"], [5])
        for i in range(s.end + 1):
            row = s.payload(i)
            self.assertEqual(row, safe_fields(row))
            self.assertEqual(row["used"] + row["free"], 3)
            self.assertEqual(row["completed"] + row["unfinished"], 10)
        self.assertFalse(
            safe_fields({"leader": "secret", "free": -1, "phase": "arbitrary"})
        )

    def test_window_trace_and_headless_replay(self):
        s = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(s, folder)
            trace = p.trace
            reader = PlaytestReader(Path(folder), trace.session_id)
            try:
                self.assertIn("spillback_step=0", " ".join(reader.poll()))
                p.speed = 4
                for phase, at in s.holds.items():
                    p.play()
                    while p.running:
                        p.advance()
                    self.assertEqual(
                        (p.step, p.payload()["spillback"]["phase"]), (at, phase)
                    )
                assert trace.turn_path is not None
                stream = trace.turn_path.read_bytes()
                self.assertEqual(stream, b"".join(s.turns()))
                proof = s.verify(trace.turn_path)
                self.assertTrue(proof["passed"])
                p.verified(proof)
                self.assertIn("spillback_verified=1", " ".join(reader.poll()))
                p.seek(738)
                self.assertEqual(trace.turn_path.read_bytes(), stream)
                p.seek(s.end)
                p.play()
                self.assertEqual(trace.session_id, p.trace.session_id)
                self.assertNotEqual(trace.run_id, p.trace.run_id)
                self.assertTrue(trace.closed)
            finally:
                p.close()
            self.assertEqual(
                stream, b"".join(json_bytes(r) + b"\n" for r in records(trace.path))
            )
            lines = stream.splitlines(keepends=True)
            row = json.loads(lines[980])
            row["state"]["sample"]["held"]["receiver"]["free"] = 1
            lines[980] = json_bytes(row) + b"\n"
            copy = Path(folder) / "bad.jsonl"
            copy.write_bytes(b"".join(lines))
            mismatch = s.verify(copy)
            self.assertFalse(mismatch["passed"])
            self.assertEqual(mismatch["first"]["tick"], 980)
            self.assertEqual(
                mismatch["first"]["field"], "state.sample.held.receiver.free"
            )
            self.assertTrue(Path(mismatch["first"]["evidence"]).exists())

    def test_exit_separates_after_car_five_before_the_gate(self):
        pocket = self.study.config["inputs"]["receiver"]
        split = pocket["start"]
        peak = self.study.at("held", self.study.holds["peak_queue"])
        fronts = {v["slot"]: v["x"] for v in peak["vehicles"]}
        self.assertLess(fronts[5], split)
        for drop in (10, 40):

            def offset(station, drop=drop):
                return ramp_drop(station, split, drop)

            self.assertEqual(offset(fronts[5]), 0)
            self.assertEqual(offset(split), 0)
            self.assertGreater(offset(fronts[3]), 0)
            self.assertLess(offset(fronts[3]), offset(fronts[1]))
            self.assertEqual(offset(split + BEND_LENGTH), drop)
            self.assertEqual(offset(pocket["gate"]), drop)
            self.assertEqual(offset(fronts[0]), drop)
            self.assertEqual(offset(self.study.config["layout"]["length"]), drop)

    def test_checkpoint_labels_and_scoped_clicks(self):
        with tempfile.TemporaryDirectory() as folder:
            app = SpillbackWindow.__new__(SpillbackWindow)
            app.scale = 1
            app.title = "Exit spillback"
            app.view = Mock()
            app.buttons = []
            app.proof = None
            app.study = self.study
            p = Playback(self.study, folder)
            session = p.trace.session_id
            log = ClickLog(Path(folder), session)
            try:
                app.p = p
                for phase, step in {"start": 0, **self.study.holds}.items():
                    p.seek(step)
                    app.view.reset_mock()
                    app.draw()
                    labels = [
                        c.kwargs["text"] for c in app.view.create_text.call_args_list
                    ]
                    self.assertIn(LABELS[phase], labels)
                    if not p.complete:
                        for label in (
                            "Ramp split",
                            "Oakland exit ramp →",
                            "Through to Oakland →",
                        ):
                            self.assertEqual(labels.count(label), 2)
                        # Both the overview and detail must keep the split
                        # visible in both panels, even on an empty road.
                        self.assertGreaterEqual(app.view.create_polygon.call_count, 4)
                    self.assertIn(
                        "Final trip ledger" if p.complete else "Exit storage", labels
                    )
                    action = _label(LABELS[phase])
                    self.assertEqual(action, phase)
                    assert action is not None
                    run, state = _snapshot(
                        SimpleNamespace(p=p), "spillback", p.trace.run_id
                    )
                    log.emit(
                        run_id=run,
                        demo="spillback",
                        surface="main",
                        button=1,
                        x=1,
                        y=1,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(folder), session).poll())
            finally:
                p.close()
