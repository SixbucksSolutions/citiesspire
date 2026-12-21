"""Exercise the commute viewer against fresh release CLI evidence without Tk."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from intake_study import WINDOW, build
from native_commute_demo import lane_names
from native_commute_playback import Playback
from native_commute_study import Study
from native_commute_telemetry import safe_fields
from sim_identity import json_bytes


class CommuteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.case = cls.root / "commute"
        subprocess.run(
            [build(), "--commute-check", cls.case],
            capture_output=True,
            check=True,
            timeout=120,
            creationflags=WINDOW,
        )

    def test_worker_switch_and_client_replay(self):
        study = Study(self.case)
        p = Playback(study, self.root)
        self.addCleanup(p.close)
        session = p.trace.session_id
        reference = (self.case / "one.jsonl").read_bytes()
        rows = reference.splitlines()
        self.assertEqual(len(rows), 1135)
        self.assertEqual(p.payload()["native_commute"]["mode"], "one_two")
        self.assertEqual(p.payload()["native_commute"]["slot"], 101)
        p.seek(418)
        for mode, before, after in (
            ("one_two", 1, 2),
            ("two_one", 2, 1),
            ("one", 1, 1),
            ("two", 2, 2),
        ):
            with self.subTest(mode=mode):
                prior = p.step
                p.switch(mode)
                self.assertEqual(p.step, prior)
                self.assertEqual(p.trace.session_id, session)
                for step, workers in ((418, before), (419, after)):
                    p.seek(step)
                    state = p.payload()["native_commute"]
                    self.assertEqual(state["mode"], mode)
                    self.assertEqual(state["workers"], workers)
                    self.assertEqual(state["truck_claims"], 4)
                    self.assertEqual(
                        state["phase"], "save" if step == 418 else "resume"
                    )
                    sample = json.loads(rows[step])["state"]["sample"]
                    self.assertEqual(study.sample(step), sample)
                    self.assertEqual(state["completed"], sample["counts"]["completed"])
                path = p.trace.turn_path
                assert path is not None
                self.assertEqual(path.read_bytes(), reference)
                result = study.verify(path)
                self.assertIs(result["passed"], True)
                self.assertEqual((result["matched"], result["total"]), (1135, 1135))
        p.focus(0)
        self.assertEqual(p.payload()["native_commute"]["slot"], 0)
        self.assertEqual(p.step, 419)
        p.focus(101)
        p.seek(1134)
        self.assertEqual(p.payload()["native_commute"]["completed"], 26)
        with self.assertRaises(ValueError):
            p.focus(True)
        with self.assertRaises(ValueError):
            p.switch("unknown")

    def test_first_damaged_client_frame(self):
        study = Study(self.case)
        rows = (self.case / "one.jsonl").read_bytes().splitlines(keepends=True)
        row = json.loads(rows[419])
        row["state"]["sample"]["counts"]["completed"] += 1
        rows[419] = json_bytes(row) + b"\n"
        path = self.root / "client.jsonl"
        path.write_bytes(b"".join(rows))
        result = study.verify(path)
        self.assertIs(result["passed"], False)
        self.assertEqual(result["matched"], 419)

    def test_verification_rechecks_native_evidence(self):
        study = Study(self.case)
        client = self.root / "clean.jsonl"
        client.write_bytes((self.case / "one.jsonl").read_bytes())
        for name in ("tail-2.jsonl", "save-1.json"):
            with self.subTest(name=name):
                path = self.case / name
                original = path.read_bytes()
                try:
                    changed = original.replace(b'"slot":101', b'"slot":102', 1)
                    self.assertNotEqual(changed, original)
                    path.write_bytes(changed)
                    with self.assertRaises(ValueError):
                        study.verify(client)
                finally:
                    path.write_bytes(original)

    def test_inconsistent_summary_and_missing_prefix(self):
        summary = self.case / "summary.json"
        original = summary.read_bytes()
        report = json.loads(original)
        report["checks"]["pair"]["matched"] -= 1
        self.addCleanup(summary.write_bytes, original)
        summary.write_bytes(json_bytes(report) + b"\n")
        with self.assertRaises((ValueError, OSError)):
            Study(self.case)
        summary.write_bytes(original)
        prefix = self.case / "prefix-2.jsonl"
        self.addCleanup(prefix.write_bytes, prefix.read_bytes())
        prefix.unlink()
        with self.assertRaises((ValueError, OSError)):
            Study(self.case)

    def test_lane_labels_follow_the_projected_routes(self):
        study = Study(self.case)
        for step, slot, expected in (
            (12, 0, "Essex"),
            (74, 0, "Essex → E3"),
            (419, 0, "E3"),
            (419, 101, "W4 → W3"),
        ):
            row = next(v for v in study.sample(step)["vehicles"] if v["slot"] == slot)
            self.assertEqual(lane_names(row), expected)

    def test_disallow_boolean_and_fractional_report_counters(self):
        path = self.case / "summary.json"
        raw = path.read_bytes()
        self.addCleanup(path.write_bytes, raw)
        for key, value in (("workers", True), ("first", False), ("steps", 1135.0)):
            report = json.loads(raw)
            report["runs"][0][key] = value
            path.write_bytes(json_bytes(report))
            with self.assertRaises(ValueError):
                Study(self.case)

    def test_bounded_diagnostics(self):
        self.assertEqual(
            safe_fields({"workers": 2, "mode": "one_two", "truck_claims": 4}),
            {"workers": 2, "mode": "one_two", "truck_claims": 4},
        )
        for key, value in (
            ("workers", True),
            ("workers", 3),
            ("mode", "secret"),
            ("phase", "private"),
            ("step", -1),
            ("truck_claims", 999),
            ("slot", -1),
            ("path", "private"),
        ):
            with self.subTest(key=key, value=value):
                self.assertEqual(safe_fields({key: value}), {})
