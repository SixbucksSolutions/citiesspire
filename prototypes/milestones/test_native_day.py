"""Exercise the release gateway workday and audit actual stream bytes."""

import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from intake_study import WINDOW, build
from native_day_playback import Playback
from native_day_reference import check
from native_day_study import MIDNIGHT, Study, read_report, total
from native_day_telemetry import safe_fields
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
