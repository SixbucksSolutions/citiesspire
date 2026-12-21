"""Exercise the release gateway workday and audit actual stream bytes."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from intake_study import WINDOW, build
from native_day_playback import Playback
from native_day_reference import check
from native_day_study import MIDNIGHT, Study, read_report, total
from native_day_telemetry import safe_fields
from native_trip_playback import Playback as TripPlayback
from native_trip_study import Study as TripStudy
from native_trip_telemetry import safe_fields as trip_fields
from playtest_events import PlaytestReader


class DayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.case = cls.root / "day"
        cls.cmd = [build(), "--full-day", cls.case]
        out = subprocess.run(
            cls.cmd, capture_output=True, creationflags=WINDOW, timeout=600, check=True
        )
        if out.stdout != (cls.case / "summary.json").read_bytes():
            raise AssertionError("Incomplete native workday summary")
        cls.report = json.loads(out.stdout)

    def test_reconstruct_all_requests_and_arrivals(self):
        check(self.case)
        r = self.report
        self.assertEqual(r["steps"], 1047427)
        self.assertEqual(
            [
                total(r["midnight"], key)
                for key in ("requested", "arrived", "active", "offmap", "unserved")
            ],
            [231000, 230239, 761, 0, 0],
        )
        self.assertEqual((r["peak_active"], r["peak_elapsed"]), (8379, 354041))
        self.assertEqual((r["final"]["cars"], r["final"]["trucks"]), (225040, 5960))
        self.assertEqual(total(r["final"], "arrived"), 231000)
        self.assertEqual(total(r["final"], "unfinished"), 0)
        self.assertEqual(r["clearance_steps"], r["steps"] - MIDNIGHT)
        self.assertEqual(r["receipt"]["pose_checks"], 4612865655)
        self.assertEqual(
            r["receipt"]["sha256"],
            "bd61a9ac50bcef3e3c73450a73ed8797ecf63c6c0589632c2ab1cb56ebe9c851",
        )
        self.assertEqual([len(side) for side in r["route_counts"]], [24, 13])

    def test_follow_both_commutes_against_untagged_day(self):
        case = self.root / "follow"
        for command in (
            [self.cmd[0], "--follow-day", case, "40067", "83277"],
            [
                sys.executable,
                "-B",
                Path(__file__).with_name("native_trip_reference.py"),
                case,
                self.case,
                "--save",
            ],
        ):
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                creationflags=WINDOW,
                timeout=600,
            )
            self.assertEqual(result.returncode, 0, result.stderr[-500:])

        study = TripStudy(case)
        self.assertEqual(study.observed["final"], self.report["final"])
        self.assertEqual(study.observed["sha256"], self.report["receipt"]["sha256"])
        self.assertEqual(study.starts, [0, 35190])
        self.assertEqual(study.end, 62001)
        self.assertEqual([t.stats["route"] for t in study.trips], [14, 9])
        self.assertEqual([t.stats["stopped_steps"] for t in study.trips], [15505, 5402])
        play = TripPlayback(study, self.root)
        self.addCleanup(play.close)
        reader = PlaytestReader(self.root, play.trace.session_id)
        self.assertIn("native_trip_phase=request", " ".join(reader.poll()))
        for (side, label), step in study.holds.items():
            if step:
                play.play()
                while play.running:
                    play.advance()
            self.assertEqual(play.step, step, (side, label))
            data = play.payload()["native_trip"]
            self.assertEqual(data["side"], side)
            if label == "First brake":
                self.assertLess(data["after"], data["before"])
                self.assertEqual(data["reason"], "leader" if side == "west" else "seam")
                self.assertGreater(data["room_mm"], 0)
        self.assertTrue(play.complete)
        play.verify()
        self.assertIn("native_trip_verified=1", " ".join(reader.poll()))
        play.seek(study.starts[1] - 1)
        self.assertEqual(play.current["event"], "exit")
        play.seek(play.step + 1)
        self.assertEqual(play.current["event"], "wait")
        self.assertEqual(
            trip_fields({"reason": [], "path": "secret", "after": True, "step": -2}), {}
        )
        # Neither stale client summaries nor edits to a skipped movement
        # can keep the verified state.
        receipt = case / "headless.json"
        original = receipt.read_bytes()
        changed = json.loads(original)
        changed["trips"][1]["brake_steps"] -= 1
        receipt.write_text(json.dumps(changed), encoding="utf8")
        play.verify()
        self.assertFalse(play.payload()["native_trip"]["passed"])
        receipt.write_bytes(original)
        with (case / "west.jsonl").open("r+b") as f:
            f.seek(1500)
            f.write(b"!")
        play.verify()
        self.assertFalse(play.payload()["native_trip"]["verified"])

    def test_read_only_replay_and_feedback(self):
        s = Study(self.case)
        p = Playback(s, self.root)
        self.addCleanup(p.close)
        reader = PlaytestReader(self.root, p.trace.session_id)
        self.assertIn("native_day_phase=start", " ".join(reader.poll()))
        for label in (
            "AM rush",
            "Peak active",
            "PM rush",
            "Midnight",
            "+5 min",
            "Last exit",
        ):
            p.seek(s.holds[label])
            self.assertIn(
                "native_day_elapsed=" + str(p.current["elapsed"]),
                " ".join(reader.poll()),
            )
        self.assertTrue(p.complete)
        p.verify()
        self.assertEqual(p.payload()["native_day"]["verified"], 1)
        path = self.case / "day.jsonl"
        # A damaged unsampled movement must also invalidate playback.
        with path.open("r+b") as f:
            f.readline()
            off = f.tell()
            old = f.read(1)
            try:
                f.seek(off)
                f.write(b"!")
                f.flush()
                p.verify()
                self.assertFalse(p.payload()["native_day"]["passed"])
                p.play()
                self.assertFalse(p.payload()["native_day"]["passed"])
            finally:
                f.seek(off)
                f.write(old)
        self.assertEqual(
            safe_fields(
                {
                    "phase": [],
                    "secret": "other",
                    "cars": True,
                    "active": 999999,
                    "unknown": 12,
                }
            ),
            {},
        )

    def test_report_rejects_inconsistencies_and_existing_output(self):
        path = self.case / "summary.json"
        original = path.read_bytes()
        result = subprocess.run(
            self.cmd, check=False, capture_output=True, creationflags=WINDOW, timeout=30
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(original, path.read_bytes())
        self.addCleanup(path.write_bytes, original)
        for key, value in [
            ("steps", MIDNIGHT),
            ("clearance_steps", False),
            ("cleared", False),
            ("trucks_arrived", [3019, 2940]),
            ("peak_active", 0),
        ]:
            path.write_text(json.dumps({**self.report, key: value}), encoding="utf8")
            with self.assertRaises(ValueError):
                read_report(self.case)
        changed = deepcopy(self.report)
        changed["midnight"]["counts"][0]["active"] -= 1
        path.write_text(json.dumps(changed), encoding="utf8")
        with self.assertRaises(ValueError):
            Study(self.case)
        changed = deepcopy(self.report)
        cells = changed["peak"]["flow"][0][0]
        k = next(i for i, c in enumerate(cells) if c != cells[0])
        cells[0], cells[k] = cells[k], cells[0]
        path.write_text(json.dumps(changed), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Changed peak map"):
            Study(self.case)
