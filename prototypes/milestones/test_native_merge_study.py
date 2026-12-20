"""Full-stream parity, handoff boundaries and replay for the portable merge."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixture_format import FIXTURES, read
from fixture_lab import REFERENCE, changed, generate, run
from intake_study import build
from native_merge_demo import NativeMergeWindow
from native_merge_playback import Playback
from native_merge_study import Study, body, native
from native_queue_study import compare
from sim_identity import json_bytes


@unittest.skipUnless(shutil.which("cargo"), "Rust toolchain required")
class MergeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = build()
        cls.study = Study(executable=cls.exe)

    def test_byte_exact_baseline_and_permitted_lane_change(self):
        study = self.study
        self.assertEqual(study.fingerprint, read(REFERENCE)["merge"])
        self.assertTrue(study.result["passed"])
        self.assertEqual(study.result["matched"], 939)
        self.assertEqual(study.python_values, study.rust_values)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "merge.json"
            edit = changed(generate("merge"))
            path.write_bytes(json_bytes(edit))
            result = native(self.exe, path)
            self.assertNotEqual(result, study.lines)
            self.assertEqual(result, list(run(edit)))

    def test_reject_other_cases_without_emitting_partial_output(self):
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            native(self.exe, FIXTURES / "queue.json")
        self.assertFalse(failure.exception.stdout)

    def test_reservation_and_rear_clearance(self):
        study = self.study
        self.assertEqual(
            study.holds,
            {
                "yield": 42,
                "reserve": 63,
                "release": 89,
                "car": 460,
                "truck": 853,
                "final": 938,
            },
        )
        values = study.rust_values
        self.assertLess(values[42]["gap"], 0)
        self.assertLess(values[62]["gap"], values[62]["needed"])
        self.assertEqual((values[63]["gap"], values[63]["needed"]), (14.4, 13.8625))
        self.assertEqual(
            [i for i, v in enumerate(values) if v["owner"] != -1], list(range(63, 89))
        )
        for step in range(63, 89):
            self.assertEqual(values[step]["owner"], 0)
            self.assertEqual(values[step]["lanes"], [3, 2])
            car = body(study.sample(step), 0)
            truck = body(study.sample(step), 1)
            assert car is not None and truck is not None
            self.assertGreater(car["x"] - car["length"], truck["x"])
        self.assertEqual(values[89]["lanes"], [2])
        for slot, key in enumerate(("car_exit", "truck_exit")):
            exit_step = values[-1][key]
            self.assertEqual(values[exit_step - 1][key], -1)
            self.assertIsNotNone(body(study.sample(exit_step - 1), slot))
            self.assertIsNone(body(study.sample(exit_step), slot))
        self.assertEqual(values[-1]["brakes"], 3)
        self.assertEqual(values[-1]["completed"], 10)
        self.assertTrue(all(study.report()["summary"]["checks"].values()))

    def test_saved_window_steps_and_first_difference(self):
        with tempfile.TemporaryDirectory() as folder:
            study = Study(executable=self.exe, directory=folder)
            p = Playback(study, folder)
            try:
                p.speed = 4
                for phase, step in study.holds.items():
                    p.play()
                    for _ in range(study.end + 1):
                        if not p.running:
                            break
                        p.advance()
                    self.assertEqual(p.step, step)
                    self.assertEqual(p.payload()["native_merge"]["phase"], phase)
                path = p.trace.turn_path
                assert path is not None
                self.assertEqual(path.read_bytes(), b"".join(study.lines))
                result = study.verify(path)
                self.assertTrue(result["passed"])
                p.verified(result)
                lines = study.lines.copy()
                row = json.loads(lines[63])
                row["state"]["sample"]["vehicles"][0]["lanes"] = [3]
                lines[63] = json_bytes(row) + b"\n"
                copy = Path(folder) / "copy.jsonl"
                copy.write_bytes(b"".join(lines[:-1]))
                fault = study.verify(copy)
                self.assertFalse(fault["passed"])
                first = fault["first"]
                assert first is not None
                self.assertEqual(first["record"], 64)
                self.assertEqual(first["tick"], 63)
                self.assertEqual(
                    first["field"], "state.sample.vehicles[0].lanes.length"
                )
                evidence = Path(first["evidence"])
                self.assertEqual(
                    (evidence / "reference.jsonl").read_bytes(), study.lines[63]
                )
                self.assertEqual((evidence / "candidate.jsonl").read_bytes(), lines[63])
                invalid = compare(lines[:1], [b"unreadable"], directory=folder)
                self.assertFalse(invalid["passed"])
                self.assertEqual(invalid["first"]["record"], 1)
                self.assertEqual(path.read_bytes(), b"".join(study.lines))
            finally:
                p.close()

    def test_recheck_failure_clears_a_previous_success(self):
        with tempfile.TemporaryDirectory() as folder:
            window = NativeMergeWindow.__new__(NativeMergeWindow)
            window.timer = None
            window.study = self.study
            window.p = Playback(self.study, folder)
            try:
                window.proof = self.study.result
                with (
                    patch.object(window, "draw"),
                    patch.object(
                        self.study,
                        "verify",
                        side_effect=subprocess.TimeoutExpired("case", 1),
                    ),
                ):
                    window.check()
                self.assertFalse(window.proof["passed"])
                self.assertTrue(window.proof["unavailable"])
            finally:
                window.p.close()
