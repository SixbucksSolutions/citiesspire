"""Matched trips, first divergence, missing evidence and local playback controls."""

import tempfile
import unittest
from array import array
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from native_policy_demo import aggregate, day_clock, saved
from native_policy_map import draw_map
from native_policy_playback import Playback
from native_policy_run import record
from native_policy_study import PAIRS, Case, Study, compare, identity
from native_policy_telemetry import safe_fields
from playtest_events import PlaytestReader


def arm(mode, values):
    return SimpleNamespace(
        mode=mode,
        exit=values,
        travel=sum(values),
        focus=[0, 0, values[1]],
        poses={0: (0, 0, 0), 1: (0, 1, 1)},
        truck={},
        events=[],
        steps=200,
        pass_count=0,
        peak=0,
        waiting=0,
        starts=0,
        clearance=0,
        backlog=0,
    )


def fixture():
    obj = Study.__new__(Study)
    obj.cases = {k: arm(k, [8, 6, 5]) for k in ("mandatory", "all", "mixed", "toggle")}
    obj.slot = 1
    obj.net = {"links": [{"key": "west.deck.D1.part.1"}]}
    obj.effects = {
        k: compare(obj.cases[a], obj.cases[b], 1) for k, (a, b) in PAIRS.items()
    }
    obj.holds = {
        "Request": 0,
        "Before": 2,
        "Pull out": 3,
        "Lane clear": 39,
        "Alongside": 80,
        "Return": 132,
        "Back in": 168,
        "Arrivals": 185,
        "Clear": 199,
    }
    obj.cases["toggle"].events = [
        [3, 1, 0, 1, True],
        [39, 1, 0, 1, False],
        [132, 1, 1, 0, True],
        [168, 1, 1, 0, False],
    ]
    obj.matched = 800
    obj.end = 199
    return obj


class MatchedTests(unittest.TestCase):
    def test_signs_and_extremes_include_zero_and_harm(self):
        a = arm("mixed", [10, 20, 30, 40])
        b = arm("toggle", [12, 15, 30, 45])
        e = compare(a, b, 1)
        self.assertEqual((e.earlier, e.later, e.same), (1, 2, 1))
        self.assertEqual((e.selected, e.net - e.selected, e.net), (5, -7, -2))
        self.assertEqual((e.best, e.worst), (1, 3))
        self.assertEqual(aggregate(-12), "1.00 s lost")
        self.assertEqual(saved(-33), "2.75 s later")
        zero = compare(a, a, 1)
        self.assertEqual((zero.net, zero.best, zero.worst), (0, None, None))
        self.assertEqual(saved(0), "No change")
        self.assertEqual(identity(117000), ("east", 0))
        self.assertEqual(identity(116999), ("west", 116999))

    def test_missing_pair_or_wrong_totals_fail(self):
        with self.assertRaises(ValueError):
            compare(arm("a", [1, 2, 3]), arm("b", [1, 2]), 0)
        a = arm("a", [1, 2])
        a.travel += 1
        with self.assertRaisesRegex(ValueError, "Unbalanced"):
            compare(a, arm("b", [1, 2]), 0)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                Study(d)
            with self.assertRaises(ValueError):
                record(Path(d) / "invalid", 2)
            self.assertFalse((Path(d) / "invalid").exists())

    def test_odd_truck_keeps_its_route_with_no_pass(self):
        s = fixture()
        s.net = {
            "paths": [[0, 1, 2]],
            "links": [
                {"key": key, "length_mm": 100000}
                for key in (
                    "west.meter.1",
                    "west.deck.D1.part.1",
                    "west.sf.receiving.1",
                )
            ],
        }
        for c in s.cases.values():
            c.focus = [0, 0, 2, 0, 0, 0, 0, True, 0, False]
            c.events = []
            c.wait = c.braking = c.passes = c.brakes = [0] * 3
        a, b = s.cases["mixed"], s.cases["toggle"]
        b.focus[9] = True
        Study._check_driver(a, b)
        self.assertNotIn("Pull out", s._holds(a, b))
        canvas = Mock()
        draw_map(canvas, s, 0)
        self.assertTrue(
            any("Truck 1" in call.args[2] for call in canvas.text.call_args_list)
        )

    def test_last_vehicle_coalesces_arrival_and_clear(self):
        study = fixture()
        for c in study.cases.values():
            c.steps = 1047427
            c.events = []
            c.focus[0] = 1036000
            c.exit[study.slot] = 1047426
        a, b = study.cases["mixed"], study.cases["toggle"]
        study.holds = study._holds(a, b)
        self.assertEqual(
            study.holds, {"Request": 1036000, "Midnight": 1036799, "Clear": 1047426}
        )
        study.end = 1047426
        with tempfile.TemporaryDirectory() as d:
            play = Playback(study, Path(d))
            try:
                for label in ("midnight", "clear"):
                    play.play()
                    for _ in range(200):
                        if not play.running:
                            break
                        play.advance()
                    self.assertEqual(play.phase, label)
            finally:
                play.close()

    def test_clock_includes_day_and_fraction(self):
        self.assertEqual(day_clock(192924), "04:27:57.00")
        self.assertEqual(day_clock(1047427), "D+1 00:14:45.58")

    def test_driver_cannot_change_before_accepted_pass(self):
        s = fixture()
        b = s.cases["toggle"]
        b.poses[2] = (0, 2, 2)
        with self.assertRaisesRegex(ValueError, "at 2"):
            Study._check_driver(s.cases["mixed"], b)
        b.events = []
        a = s.cases["mixed"]
        a.poses = b.poses
        a.exit[0] += 1
        a.focus[2] = b.focus[2] = 3
        with self.assertRaisesRegex(ValueError, "without a pass"):
            Study._check_driver(a, b)

    def test_receipt_or_summary_changes_fail_closed(self):
        s = fixture()
        s.root = Path(".")
        s.audit = b"{}"
        with (
            patch("native_policy_study._read", return_value=b'{"changed":true}'),
            self.assertRaisesRegex(ValueError, "Audit changed"),
        ):
            s.verify()
        s.cases["mandatory"].report = {"steps": 200}
        with (
            patch("native_policy_study._read", return_value=b"{}"),
            patch("native_policy_study._snapshot", return_value=({"steps": 199}, {})),
            self.assertRaisesRegex(ValueError, "Changed mandatory"),
        ):
            s.verify()

    def test_incomplete_lane_sequence_rejected(self):
        case = Case.__new__(Case)
        case.focus = [0, 0, 2]
        case.poses = {0: (0, 0, 0), 1: (0, 1, 1)}
        case.events = [[0, 1, 0, 1, True]]
        case.passes = array("I", [0, 1])
        with self.assertRaisesRegex(ValueError, "Unfinished maneuver"):
            case._inspect(1)

    def test_navigation_pauses_feedback_and_restart(self):
        study = fixture()
        with tempfile.TemporaryDirectory() as d:
            p = Playback(study, Path(d))
            try:
                reader = PlaytestReader(Path(d), p.trace.session_id)
                self.assertIn("native_policy_phase=request", " ".join(reader.poll()))
                for speed in (1, 2, 4):
                    p.speed = speed
                    for label, k in list(study.holds.items())[1:]:
                        p.play()
                        for _ in range(300):
                            if not p.running:
                                break
                            p.advance()
                        self.assertFalse(p.running)
                        self.assertEqual(p.step, k)
                        self.assertEqual(p.changing, label in ("Pull out", "Return"))
                    p.compare("Mixed")
                    self.assertEqual(p.payload()["native_policy"]["mode"], "mixed")
                    with patch.object(study, "verify", return_value=800):
                        p.verify()
                    self.assertTrue(p.payload()["native_policy"]["verified"])
                    with patch.object(study, "verify", side_effect=OSError):
                        p.verify()
                    self.assertFalse(p.payload()["native_policy"]["verified"])
                    p.seek(0)
                    self.assertEqual(p.panel, "One driver")
                    self.assertFalse(p.payload()["native_policy"]["passed"])
                p.seek(p.end)
                reader.poll()
                p.play()
                self.assertTrue(p.running)
                self.assertEqual(p.step, 0)
                self.assertNotIn("paused tick=0", " ".join(reader.poll()))
            finally:
                p.close()
        self.assertEqual(
            safe_fields(
                {
                    "net": -4,
                    "policy": "bad",
                    "passed": 2,
                    "secret": "private",
                    "phase": {},
                    "total": -1,
                }
            ),
            {"net": -4},
        )
