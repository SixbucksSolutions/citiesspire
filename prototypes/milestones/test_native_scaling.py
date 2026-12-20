"""Native release smoke tests including byte equality, timing and the chart session."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from intake_study import build
from native_scaling_demo import NativeScalingWindow
from native_scaling_playback import Playback, Study
from native_scaling_study import (
    LOADS,
    ROWS,
    best,
    check,
    first_dip,
    host,
    load,
    series,
    summarize,
    sweep,
    validate,
)
from native_scaling_telemetry import safe_fields
from playtest_events import PlaytestReader


class ScalingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.exe = build()
        # Exercise the threaded path even on a single-CPU test runner.
        with patch(
            "native_scaling_study.host", return_value={**host(), "worker_limit": 2}
        ):
            cls.report = sweep(repeats=1, limit=2, exe=cls.exe, directory=cls.folder)

    def test_same_traffic_for_timing_and_proof(self):
        path = self.folder / "sample.json"
        path.write_text(json.dumps(self.report), encoding="utf8")
        report = load(path)
        for size in LOADS:
            traffic = report["traffic"][str(size)]
            self.assertEqual(traffic["requested"], size * 30)
            self.assertEqual(traffic["transfers"], size * 5)
            self.assertEqual(
                traffic["requested"],
                traffic["active"] + traffic["completed"] + traffic["offmap"],
            )
            one, two = series(report, size)
            self.assertEqual([one["matched"], two["matched"]], [ROWS, ROWS])
            self.assertEqual(one["speedup"], 1)
            self.assertEqual(one["shifted"], 0)
            self.assertEqual(two["shifted"], traffic["ledger"][19][1])
            self.assertGreater(two["changing"], 0)
            self.assertEqual(two["transfers"], size * 5)
            self.assertAlmostEqual(two["speedup"], one["median_ms"] / two["median_ms"])
            self.assertAlmostEqual(
                two["throughput"] / two["rate"], traffic["updates"] / 90
            )

    def test_reject_bad_evidence(self):
        for key, value in [
            ("process_ns", 0),
            ("client_ns", -1),
            ("peak_bytes", 0),
            ("commit_ns", float("nan")),
            ("shifted", 1),
            ("worker_ns", [0]),
            ("tick_ns", [1] * 90),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                bad = copy.deepcopy(self.report)
                bad["rows"][0]["trials"][0][key] = value
                validate(bad)
        bad = copy.deepcopy(self.report)
        bad["rows"][1]["proof"]["matched"] -= 1
        with self.assertRaises(ValueError):
            validate(bad)
        bad = copy.deepcopy(self.report)
        bad["traffic"]["8"]["ledger"][50][1] += 1
        with self.assertRaises(ValueError):
            validate(bad)
        with (
            patch("native_scaling_study.trial", return_value=({}, {})),
            self.assertRaisesRegex(ValueError, "Unmatched measured ledger"),
        ):
            sweep(limit=1, repeats=1, exe=self.exe, directory=self.folder)

    def test_summary_distinguishes_peaks_from_rate(self):
        row = copy.deepcopy(self.report["rows"][0])
        tr = row["trials"][0]
        tr.update(elapsed_ns=90_000_000, tick_ns=[1_000_000] * 90, peak_bytes=1048576)
        row["trials"] = [
            tr,
            tr,
            dict(
                tr,
                elapsed_ns=98_000_000,
                tick_ns=[9_000_000] + [1_000_000] * 89,
                peak_bytes=2097152,
            ),
        ]
        summary = summarize(row, {"updates": 9000})
        self.assertEqual(
            [
                summary[k]
                for k in (
                    "median_ms",
                    "rate",
                    "throughput",
                    "p95_ms",
                    "worst_ms",
                    "worst_trial",
                    "worst_tick",
                    "peak_mib",
                )
            ],
            [90, 1000, 100000, 1, 9, 3, 0, 2],
        )
        tr["peak_bytes"] = None
        self.assertIsNone(summarize(row, {"updates": 9000})["peak_mib"])
        seq = [{"rate": x} for x in (4, 5, 5, 8, 7)]
        self.assertIs(first_dip(seq), seq[2])
        self.assertIs(best(seq), seq[3])
        self.assertIsNone(first_dip(seq[:2]))

    def test_preserve_first_difference_and_restore(self):
        p = Playback(Study(self.report, self.exe, self.folder), self.folder)
        self.addCleanup(p.close)
        reader = PlaytestReader(self.folder, p.trace.session_id)
        self.assertIn("native_scaling_step=1", " ".join(reader.poll()))
        p.play()
        p.advance()
        self.assertFalse(p.running)
        self.assertTrue(p.complete)
        self.assertIn("native_scaling_workers=2", " ".join(reader.poll()))
        old = p.trace
        p.select(8)
        self.assertNotEqual(old.run_id, p.trace.run_id)
        self.assertEqual(old.session_id, p.trace.session_id)
        p.verify(True)
        state = p.payload()["native_scaling"]
        self.assertEqual(
            (state["detected"], state["passed"], state["first"]), (1, 0, 239)
        )
        proof = p.proof
        assert proof is not None
        self.assertEqual(proof["matched"], 239)
        path = Path(proof["first"]["evidence"]) / "summary.json"
        saved = path.read_bytes()
        self.assertEqual(json.loads(saved)["first"], proof["first"])
        p.verify()
        self.assertEqual(p.payload()["native_scaling"]["verified"], 1)
        self.assertEqual(path.read_bytes(), saved)
        proof["first"]["field"] = "unrelated"
        result = SimpleNamespace(stdout=json.dumps(proof).encode(), returncode=1)
        with patch("native_scaling_study.subprocess.run", return_value=result):
            self.assertFalse(
                check(self.exe, 8, 1, inject=True, directory=self.folder)[
                    "expected_fault"
                ]
            )
        with patch.object(p.study, "verify", side_effect=ValueError):
            p.verify()
        self.assertTrue(p.payload()["native_scaling"]["unavailable"])
        self.assertEqual(
            safe_fields(
                {"workers": 65, "cpu": "name", "evidence": "path", "injected": True}
            ),
            {"injected": 1},
        )

    def test_memory_curve_does_not_join_across_missing_values(self):
        app = Mock()
        app.px.side_effect = round
        app.p.step = 2
        app.study.rows = [{"peak_mib": v} for v in [10, None, 11, 12]]
        NativeScalingWindow.plot(app, 0, 0, "peak_mib", "Memory", "MiB", "cyan", 1)
        self.assertEqual(app.view.create_oval.call_count, 3)
        self.assertEqual(app.view.create_line.call_count, 1)
        self.assertIn("n/a", [c.args[2] for c in app.text.call_args_list])

    def test_single_worker_host(self):
        report = copy.deepcopy(self.report)
        report["workers"] = [1]
        report["rows"] = report["rows"][::2]
        p = Playback(Study(report, self.exe, self.folder), self.folder)
        self.addCleanup(p.close)
        p.play()
        self.assertTrue(p.complete)
        self.assertFalse(p.running)
        self.assertEqual(p.study.dip, 0)
