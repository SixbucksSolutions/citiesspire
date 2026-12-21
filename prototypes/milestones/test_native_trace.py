"""Check the desktop trace reader against fresh release CLI evidence without Tk."""

import json
import subprocess
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from intake_study import WINDOW, build
from native_trace_playback import Playback
from native_trace_study import Study
from native_trace_telemetry import safe_fields
from playtest_events import PlaytestReader


class TraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.case = Path(folder.name) / "trace"
        result = subprocess.run(
            [build(), "--trace-check", "1", cls.case],
            creationflags=WINDOW,
            capture_output=True,
            check=True,
            timeout=120,
        )
        cls.summary = cls.case / "summary.json"
        cls.original = result.stdout

    @contextmanager
    def replace_evidence(self, path, data):
        original = path.read_bytes()
        try:
            if data is None:
                path.unlink()
            else:
                path.write_bytes(data)
            yield
        finally:
            path.write_bytes(original)

    def test_cli_agreement_and_prefix(self):
        study = Study(self.case)
        self.assertEqual(study.report, json.loads(self.original))
        reference = (self.case / "sync.jsonl").read_bytes().splitlines(keepends=True)
        self.assertEqual(len(reference), 1135)
        for mode in ("queued", "slow", "failed", "queued"):
            with self.subTest(mode=mode):
                study.select(mode)
                self.assertEqual(study.mode, mode)
                self.assertEqual(study.run, study.report["runs"][mode])
                failed = mode == "failed"
                matched = 419 if failed else 1135
                path = self.case / f"{mode}.jsonl"
                self.assertEqual(path.read_bytes(), b"".join(reference[:matched]))
                proof = study.verify()
                self.assertIs(proof["passed"], not failed)
                self.assertIs(proof["prefix_verified"], failed)
                self.assertEqual(proof["matched"], matched)
                self.assertEqual(proof["total"], 1135)
                self.assertEqual(study.run["completed"], 26)

    def test_inconsistent_report(self):
        for keys, value in (
            (("runs", "queued", "samples", 0, 0), -1),
            (("runs", "slow", "samples", 0, 6), 0),
            (("runs", "sync", "samples", 0, 5), 0),
            (("runs", "queued", "peak_bytes"), 0),
            (("runs", "slow", "peak_lines"), 4097),
            (("runs", "failed", "accepted"), 419),
            (("runs", "failed", "written"), 420),
            (("runs", "failed", "error"), None),
            (("runs", "queued", "error"), "write"),
            (("runs", "slow", "total_ns"), -1),
            (("runs", "queued", "enqueue_ns"), True),
            (("runs", "failed", "tick_ns", -1), 2**80),
            (("runs", "sync_slow", "producer_tick_ns"), []),
            (("baseline", "samples", 0, 7), 999),
            (("checks", "failed", "file", "matched"), 1135),
        ):
            with self.subTest(keys=keys):
                report = json.loads(self.original)
                target = report
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                with (
                    self.replace_evidence(self.summary, json.dumps(report).encode()),
                    self.assertRaises(ValueError),
                ):
                    Study(self.case)

    def test_missing_or_changed_timing(self):
        study = Study(self.case)
        report = json.loads(self.original)
        run = report["runs"]["queued"]
        run["total_ns"] += 1
        with (
            self.replace_evidence(self.summary, json.dumps(report).encode()),
            self.assertRaises(ValueError),
        ):
            study.verify()
        del run["write_ns"]
        with (
            self.replace_evidence(self.summary, json.dumps(report).encode()),
            self.assertRaises(ValueError),
        ):
            Study(self.case)

    def test_zero_interval_and_failure_during_drain(self):
        report = json.loads(self.original)
        run = report["runs"]["failed"]
        # A writer can be descheduled until the producer has accepted every
        # line. Charge power-of-two capacities for this synthetic backlog.
        lines = (self.case / "sync.jsonl").read_bytes().splitlines(keepends=True)
        pending = 0
        for i, (row, line) in enumerate(zip(run["samples"], lines, strict=True), 1):
            pending += 1 << (len(line) - 1).bit_length()
            row[3:7] = [i, pending, 0, False]
        run.update(accepted=len(lines), peak_lines=len(lines), peak_bytes=pending)
        run["enqueue_ns"] -= run["samples"][0][2]
        run["samples"][0][2] = 0
        run["drain_ns"] += run["write_ns"]
        run["total_ns"] += run["write_ns"]
        with self.replace_evidence(self.summary, json.dumps(report).encode()):
            study = Study(self.case)
            study.select("failed")
            self.assertTrue(study.verify()["prefix_verified"])

    def test_writer_finishes_without_an_extra_movement(self):
        study = Study(self.case)
        p = Playback(study, self.case.parent)
        self.addCleanup(p.close)
        reader = PlaytestReader(self.case.parent, p.trace.session_id)
        self.assertIn("native_trace_mode=slow", " ".join(reader.poll()))
        p.seek(1134)
        state = p.payload()["native_trace"]
        self.assertEqual(state["completed"], 26)
        self.assertFalse(state["recorded"])
        p.play()
        p.advance()
        self.assertTrue(p.complete)
        p.verify()
        state = p.payload()["native_trace"]
        self.assertEqual(
            (state["movement"], state["written"], state["pending"]), (1134, 1135, 0)
        )
        self.assertTrue(state["verified"])
        self.assertIn("native_trace_verified=1", " ".join(reader.poll()))
        p.select("failed")
        self.assertEqual(p.step, 419)
        p.seek(p.end)
        p.verify()
        failure = p.payload()["native_trace"]
        self.assertTrue(failure["prefix_verified"])
        self.assertFalse(failure["verified"])
        self.assertFalse(failure["recorded"])
        self.assertEqual(failure["unwritten"], 716)
        self.assertEqual(failure["completed"], 26)
        p.select("queued")
        self.assertNotIn("verified", p.payload()["native_trace"])
        self.assertEqual(
            safe_fields(
                {"mode": "secret", "written": 1136, "path": "private", "pending": True}
            ),
            {},
        )

    def test_replay_cannot_clear_a_failed_verification(self):
        p = Playback(Study(self.case), self.case.parent)
        self.addCleanup(p.close)
        p.seek(p.end)
        with self.replace_evidence(self.case / "queued.jsonl", None):
            p.verify()
            p.play()
            p.select("queued")
            p.seek(p.end)
            state = p.payload()["native_trace"]
            self.assertTrue(state["unavailable"])
            self.assertFalse(state["passed"])
            self.assertFalse(state["recorded"])
        p.verify()
        self.assertTrue(p.payload()["native_trace"]["verified"])
        p.select("failed")
        p.seek(1134)
        sample = p.study.samples[1134]
        self.assertEqual(p.payload()["native_trace"]["pending"], sample[3])
        self.assertEqual(
            p.payload()["native_trace"]["buffer_kib"], (sample[4] + 1023) // 1024
        )

    def test_recheck_files(self):
        study = Study(self.case)
        for mode in ("queued", "slow", "sync_slow", "failed", "sync"):
            study.select(mode if mode in ("slow", "failed") else "queued")
            path = self.case / f"{mode}.jsonl"
            lines = path.read_bytes().splitlines(keepends=True)
            lines[0], lines[1] = lines[1], lines[0]
            for data in (b"".join(lines), None):
                with (
                    self.subTest(mode=mode, missing=data is None),
                    self.replace_evidence(path, data),
                ):
                    with self.assertRaises((ValueError, OSError)):
                        study.verify()
                    with self.assertRaises((ValueError, OSError)):
                        Study(self.case)
