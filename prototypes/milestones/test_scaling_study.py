"""Local publication, measurement and diagnostic regression tests."""

import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import scaling_study as study
from playtest_events import PlaytestReader
from run_trace import RunTrace
from scaling_demo import checkpoint, measure
from scaling_workers import COUNTERS, LocalTeam
from sim_identity import json_bytes
from turn_export import records


class PublicationTests(unittest.TestCase):
    def test_uneven_shards_and_worker_reuse_preserve_all_bytes(self):
        line = sample = None
        with LocalTeam() as team:
            team.reset(42, 5, 1)
            reference = [team.advance() for _ in range(23)]
            for n in (2, 4, 2):
                team.reset(42, 5, n)
                self.assertEqual(len(team.pids), n)
                for expected, counters in reference:
                    line, sample = team.advance()
                    self.assertEqual(line, expected)
                    self.assertEqual(len(line), sample["bytes"])
                    for key in COUNTERS:
                        self.assertEqual(sample[key], counters[key])
                    self.assertEqual(
                        sample["elapsed_ns"],
                        sample["compute_ns"]
                        + sample["encode_ns"]
                        + sample["coordination_ns"],
                    )
                    self.assertGreaterEqual(sample["coordination_ns"], 0)
        assert line is not None and sample is not None
        last = json.loads(line)
        self.assertEqual(json_bytes(last) + b"\n", line)
        self.assertEqual([c["index"] for c in last["corridors"]], list(range(5)))
        self.assertEqual(last["tick"], 23)
        self.assertGreater(sample["transfers"], 0)
        self.assertNotIn("elapsed_ns", last)

    def test_stale_publication_is_rejected(self):
        with LocalTeam() as team:
            team.reset(42, 2, 1)
            team.tick = 1
            with self.assertRaisesRegex(RuntimeError, "stale"):
                team.advance()

    def test_first_mismatching_event_retains_both_records(self):
        with tempfile.TemporaryDirectory() as tmp, LocalTeam() as team:
            reference = io.BytesIO()
            study._trial(team, 42, 2, 1, 3, reference)
            lines = reference.getvalue().splitlines(keepends=True)
            changed = json.loads(lines[1])
            changed["corridors"][0]["events"].append({"event": "extra"})
            altered = json_bytes(changed) + b"\n"
            wrong = io.BytesIO(lines[0] + altered + b"{}\n")
            with patch.object(
                study, "default_directory", return_value=Path(tmp) / "traces"
            ):
                row = study._trial(team, 42, 2, 2, 3, wrong)
            self.assertEqual(row["matched"], 1)
            self.assertEqual(row["targets"], {})
            self.assertEqual(study.limits([row])[0]["status"], "diverged")
            diff = row["first_difference"]
            self.assertEqual(diff["tick"], 2)
            self.assertNotEqual(altered[diff["byte"]], lines[1][diff["byte"]])
            folder = Path(diff["evidence"])
            self.assertEqual((folder / "reference.jsonl").read_bytes(), altered)
            self.assertEqual((folder / "candidate.jsonl").read_bytes(), lines[1])
            self.assertEqual(list(folder.parent.iterdir()), [folder])
            self.assertIsNone(study.first_byte(b"hello", b"hell", 1)["candidate"])


class MeasurementTests(unittest.TestCase):
    def test_opening_a_saved_report_does_not_reannounce_an_old_playtest(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = RunTrace(42, True, tmp)
            trace.emit("run_start", 0, scenario="scaling_report", source="saved")
            trace.emit("scaling_report", 90, scaling={"matched": 1080})
            trace.finish("window_close", 0)
            self.assertFalse(PlaytestReader(Path(tmp), trace.session_id).poll())

    def test_deadline_inclusive_and_tail_exposed(self):
        times = [250_000_000] * 19 + [500_000_000]
        self.assertEqual(study.p95(times), 250_000_000)
        paced = study.pacing(times, 4)
        self.assertEqual(paced["overruns"], 1)
        self.assertTrue(paced["p95_met"])
        self.assertAlmostEqual(paced["capped_rate"], 20 / 5.25)
        rows = []
        for count, load, duration in (
            (1, 4, 200),
            (1, 8, 260),
            (1, 12, 300),
            (2, 4, 160),
            (2, 8, 180),
        ):
            rows.append(
                {
                    "pairs": load,
                    "workers": count,
                    "peak_active": 20,
                    "p95_ms": duration,
                    "first_difference": None,
                    "targets": {
                        str(t): study.pacing([duration * 1_000_000], t)
                        for t in study.TARGETS
                    },
                }
            )
        one, many = [r for r in study.limits(rows) if r["target"] == 4]
        self.assertEqual(
            (one["status"], one["pairs"], one["last_pass"]), ("first miss", 8, 4)
        )
        self.assertEqual((many["status"], many["pairs"]), ("largest tested", 8))

    def test_reject_empty_or_idle_workers(self):
        for sizes, counts in (([], [2]), ([3], [4]), ([4], [1]), ([4], [0, 2])):
            with self.assertRaises(ValueError):
                study.sweep(loads=sizes, workers=counts)

    @patch.object(study, "hardware", return_value={"cpu": "fixture"})
    def test_pacing_replays_and_reports_achieved_rates(self, _hw):
        with patch.object(study.time, "sleep") as sleep:
            report = study.sweep(loads=[2], workers=[2], ticks=2, pace=True)
        self.assertTrue(report["identical"])
        self.assertEqual([r["paced_target"] for r in report["paced"]], [1, 2, 4])
        self.assertEqual(checkpoint(report)["compared"], 8)
        self.assertGreater(checkpoint(report)["paced_4x"], 0)
        self.assertTrue(sleep.called)

    @patch.object(study, "hardware", return_value={"cpu": "fixture"})
    def test_fresh_run_sends_one_checkpoint_and_repeatable_turns(self, _hw):
        with tempfile.TemporaryDirectory() as tmp:
            turns = []
            for workers in ([2], [2, 3]):
                trace = RunTrace(42, True, tmp)
                report = measure(
                    trace, 42, [3, 4], workers, 4, False, None, threading.Event()
                )
                self.assertTrue(trace.closed)
                self.assertTrue(report["identical"])
                self.assertIsNone(trace.turn_error)
                assert trace.turn_path is not None
                turns.append(trace.turn_path.read_bytes())
                self.assertEqual(
                    turns[-1],
                    b"".join(json_bytes(r) + b"\n" for r in records(trace.path)),
                )
                self.assertNotIn(b"elapsed_ns", turns[-1])
                self.assertNotIn(b"workers", turns[-1])
                self.assertEqual(len(turns[-1].splitlines()), 8)
                reader = PlaytestReader(Path(tmp), trace.session_id)
                (note,) = reader.poll()
                self.assertIn(f"scaling_matched={8 * len(workers)} ", note)
                self.assertNotIn("fixture", note)
                self.assertFalse(reader.poll())
            self.assertEqual(*turns)

    @patch.object(study, "hardware", return_value={})
    def test_cancelled_run_never_claims_a_result(self, _hw):
        with tempfile.TemporaryDirectory() as tmp:
            stop = threading.Event()
            stop.set()
            trace = RunTrace(42, True, tmp)
            with self.assertRaises(InterruptedError):
                measure(trace, 42, [2], [2], 3, False, None, stop)
            self.assertTrue(trace.closed)
            self.assertFalse(PlaytestReader(Path(tmp), trace.session_id).poll())
            assert trace.path is not None
            self.assertEqual(
                json.loads(trace.path.read_bytes().splitlines()[-1])["reason"],
                "cancelled",
            )
