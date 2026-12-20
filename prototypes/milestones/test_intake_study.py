"""The optional Rust reader must agree with independently generated v1 inputs."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from choice_flow import PythonLookup
from fixture_format import CASES, FIXTURES
from fixture_lab import changed, generate
from intake_study import Study, expected_bytes, reference
from loop_flow import Trial
from sim_identity import json_bytes
from trace_ids import trace_identity


class InitialStateTests(unittest.TestCase):
    def test_queue_before_admission(self):
        view = reference(generate("queue"))
        slots = [r["slot"] for r in view["requests"]]
        self.assertEqual(len(slots), 148)
        self.assertEqual(slots, sorted(set(slots)))
        self.assertEqual(slots[:3], [5, 10, 16])
        initial = view["initial"]
        self.assertEqual(initial["built"], ["surface", "ramp"])
        self.assertEqual(len(initial["segments"]), 6)
        self.assertEqual(len(initial["roads"]), 5)
        self.assertEqual(initial["pending_commands"][0]["after_tick"], 40)
        for key in ("active", "waiting", "completed", "due_slots"):
            self.assertEqual(initial[key], [])


@unittest.skipUnless(shutil.which("cargo"), "Standalone checks require Cargo")
class NativeIntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study()

    def test_all_cases_and_negative_controls(self):
        for case in CASES:
            with self.subTest(case=case):
                result = self.study.inspect(case)
                self.assertTrue(result["passed"])
                self.assertTrue(result["state_matched"])
                self.assertEqual(result["matched"], result["total"])
                self.assertTrue(self.study.reject(case))
                self.assertEqual(
                    self.study.invoke(FIXTURES / f"{case}.json").stdout,
                    expected_bytes(case),
                )

    def test_fresh_recordings_leave_entity_ids_and_report_unchanged(self):
        case = FIXTURES / "queue.json"
        before = self.study.invoke(case)
        before.check_returncode()
        self.assertEqual(before.stdout, expected_bytes("queue"))
        seen = set()
        for _ in range(2):
            row = json.loads(
                subprocess.check_output([self.study.executable, "--recording-ids"])
            )
            self.assertEqual(set(row), {"session_id", "run_id"})
            for kind in ("session", "run"):
                value = row[f"{kind}_id"]
                self.assertTrue(trace_identity(value, kind, legacy=False))
                suffix = value.removeprefix(f"{kind}_")
                self.assertNotIn(suffix, seen)
                seen.add(suffix)
                self.assertNotIn(value.encode(), before.stdout)
        after = self.study.invoke(case)
        after.check_returncode()
        self.assertEqual(after.stdout, before.stdout)

    def test_interventions_are_loaded_from_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            case_file = Path(folder, "test.json")
            for case in CASES:
                with self.subTest(case=case):
                    doc = changed(generate(case))
                    case_file.write_text(json.dumps(doc, indent=2), encoding="utf8")
                    result = self.study.invoke(case_file)
                    self.assertEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, json_bytes(reference(doc)) + b"\n")
                    self.assertNotEqual(result.stdout, expected_bytes(case))

    def test_unsupported_documents_fail_without_partial_results(self):
        with tempfile.TemporaryDirectory() as folder:
            case_file = Path(folder, "bad.json")
            for raw in (
                b'{"case":"queue","case":"merge"}',
                b"\xff",
                b" " * 262145,
                b'{"case":"queue","seed":false}',
            ):
                case_file.write_bytes(raw)
                result = self.study.invoke(case_file)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(result.stdout)
                self.assertIn(b"traffic-case:", result.stderr)

    def test_cli_check_including_single_byte_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            expected = expected_bytes("queue")
            path = Path(folder, "reference.json")
            args = [self.study.executable, FIXTURES / "queue.json", "--check", path]
            path.write_bytes(expected)
            result = subprocess.run(args, capture_output=True, check=True)
            self.assertEqual(result.stdout, expected)
            path.write_bytes(expected[:12] + b"?" + expected[13:])
            bad = subprocess.run(args, capture_output=True, check=False)
            self.assertEqual(bad.returncode, 1)
            self.assertFalse(bad.stdout)
            self.assertIn(b"byte 12 ", bad.stderr)

    def test_safe_lookup_against_stopped_merge(self):
        data = json.loads(subprocess.check_output([self.study.executable, "--probe"]))
        trial = Trial(PythonLookup())
        self.assertEqual(data["step"], trial.holds["queue"])
        rows = trial.at(data["step"])["vehicles"]

        def leader(slot, lane):
            origin = next(v for v in rows if v["slot"] == slot)
            candidates = [
                (v["x"], v["slot"])
                for v in rows
                if v is not origin and lane in v["lanes"] and v["x"] >= origin["x"]
            ]
            return min(candidates)[1] if candidates else None

        self.assertEqual(data["car_lane_2"], leader(0, 2))
        self.assertEqual(data["car_lane_3"], leader(0, 3))
        self.assertEqual(data["follower_lane_2"], leader(2, 2))
