"""Check the peak evidence across native workers, Python FIFO and the viewer."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from intake_study import WINDOW, build
from native_peak_playback import Playback
from native_peak_reference import check
from native_peak_study import TOTAL, Study, timing, validate_frame, zero
from native_peak_telemetry import safe_fields
from playtest_events import PlaytestReader


class MorningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.case = cls.root / "morning"
        cls.command = [build(), "--morning-peak", cls.case]
        result = subprocess.run(
            cls.command,
            capture_output=True,
            creationflags=WINDOW,
            timeout=480,
            check=True,
        )
        if result.stdout != (cls.case / "summary.json").read_bytes():
            raise AssertionError("Summary differs from the command output")

    def test_independent_demand_and_fifo(self):
        check(self.case)
        s = Study(self.case)
        for stage, percent in zip(s.report["stages"], (25, 50, 100), strict=True):
            s.select(percent)
            self.assertEqual(stage["receipt"]["matched"], TOTAL)
            self.assertEqual(len(s.frames), 421)
            self.assertEqual(s.frames[-1]["second"], 36000)
            self.assertEqual(s.frames[0], zero())
            self.assertEqual(
                s.frames[120]["micro"][0]["requested"]
                - s.frames[60]["micro"][0]["requested"],
                9368 * percent // 100,
            )
        total = s.frames[-1]["micro"]
        self.assertEqual([r["requested"] for r in total], [48338, 27520])
        self.assertEqual([r["requested"] for r in s.frames[60]["micro"]], [5061, 815])
        self.assertEqual([r["arrived"] for r in s.frames[-1]["fifo"]], [41697, 26304])
        self.assertTrue(any(v[3] == 0 for v in s.sample(s.holds["Peak queue"])["exit"]))
        self.assertEqual([r["arrived"] for r in total], [41086, 26175])
        self.assertGreater(s.metrics["two"]["wall_ms"], 0)

    def test_non_destructive_and_mismatch(self):
        s = Study(self.case)
        before = (self.case / "summary.json").read_bytes()
        fail = subprocess.run(
            self.command,
            check=False,
            capture_output=True,
            creationflags=WINDOW,
            timeout=30,
        )
        self.assertNotEqual(fail.returncode, 0)
        self.assertEqual((self.case / "summary.json").read_bytes(), before)
        p = Playback(s, self.root)
        self.addCleanup(p.close)
        reader = PlaytestReader(self.root, p.trace.session_id)
        self.assertIn("native_peak_percent=100", " ".join(reader.poll()))
        p.seek(s.holds["Peak queue"])
        self.assertGreater(p.payload()["native_peak"]["stopped"], 0)
        session = p.trace.session_id
        at = p.step
        p.select(25)
        self.assertEqual(p.step, at)
        self.assertEqual(p.trace.session_id, session)
        with (self.case / "peak-25.jsonl").open("r+b") as file:
            orig = file.read(1)
            try:
                file.seek(0)
                file.write(b"!")
                file.flush()
                p.verify()
                self.assertFalse(p.payload()["native_peak"]["passed"])
                p.select(50)
                self.assertFalse(p.payload()["native_peak"]["passed"])
            finally:
                file.seek(0)
                file.write(orig)
        p.seek(p.end)
        p.verify()
        self.assertTrue(p.payload()["native_peak"]["verified"])
        self.assertIn("native_peak_verified=1", " ".join(reader.poll()))

    def test_reject_inconsistent_evidence(self):
        s = Study(self.case)
        m = s.report["stages"][-1]["metrics"]["one"]
        with self.assertRaises(ValueError):
            timing({**m, "wall_ns": m["wall_ns"] - 1})
        with self.assertRaises(ValueError):
            timing({**m, "wall_ns": max(m["west_ns"], m["east_ns"]) - 1}, parallel=True)
        for key, value in [
            ("p95_ns", True),
            ("worst_ns", m["wall_ns"] + 1),
            ("ticks", 1),
            ("slowest", "invalid"),
        ]:
            with self.assertRaises(ValueError):
                timing({**m, key: value})
        f = s.sample(1)
        for key, value in [("second", 42), ("exit", [[9, 2, -99999, 0, False]])]:
            with self.assertRaises(ValueError):
                validate_frame({**f, key: value}, zero())
        self.assertEqual(
            safe_fields(
                {
                    "phase": "other",
                    "path": "private",
                    "percent": 80,
                    "requested": True,
                    "second": 36001,
                }
            ),
            {},
        )
        self.assertTrue(json.loads((self.case / "summary.json").read_bytes())["passed"])
