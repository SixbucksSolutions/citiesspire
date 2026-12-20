"""Check actual native traffic, stream boundaries and saved diagnostic evidence."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from choice_flow import Trial
from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from intake_study import WINDOW
from loop_flow import LENGTH, STOP_X, demand
from playtest_events import PlaytestReader
from sim_identity import entity_id, json_bytes
from stream_playback import Playback
from stream_study import MODES, WAVE, Study, plan
from stream_telemetry import CASES, LABELS, safe_fields
from turn_export import records


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.study = Study(waves=2, directory=temp.name)

    def setUp(self):
        self.study.select("short")

    def test_memory_evidence_and_first_changed_turn(self):
        short, long, delay = (self.study.cases[key] for key in MODES)
        self.assertEqual((short.result["total"], long.result["total"]), (960, 1920))
        for c in short, long:
            self.assertTrue(c.result["passed"])
            self.assertEqual(c.result["matched"], c.waves * WAVE)
            self.assertEqual(len(c.rows), 9)
            self.assertEqual(c.report["preview_rows"], 9)
            self.assertLess(c.report["preview_bytes"], c.result["bytes"])
            self.assertEqual(
                {p.name for p in c.folder.iterdir()}, {"manifest.json", "preview.jsonl"}
            )
            self.assertEqual(
                json.loads((c.folder / "manifest.json").read_bytes())["comparison"],
                c.result,
            )
            self.assertEqual(
                set(c.report["cost_ns"]), {"produce", "encode", "validate", "compare"}
            )
        self.assertFalse(delay.result["passed"])
        expected = 3 * WAVE + 230
        first = delay.first
        assert delay.pair is not None
        self.assertEqual(first["record"], expected + 1)
        self.assertEqual(first["tick"], expected)
        self.assertEqual(first["substep"], 2)
        self.assertEqual(first["field"], "state.sample.east.counts.queued")
        self.assertEqual(first["vehicle_field"], "state.sample.east.vehicles[0].speed")
        self.assertEqual((first["expected"], first["actual"]), (0, 5))
        self.assertEqual(len(first["vehicle_ids"]), 5)
        self.assertEqual(long.rows[expected], delay.pair[0])
        self.assertEqual(
            delay.pair[0]["state"]["sample"]["west"],
            delay.pair[1]["state"]["sample"]["west"],
        )
        self.assertEqual(delay.result["matched"], expected)
        self.assertEqual(max(delay.rows), expected)
        files = Path(first["evidence"])
        self.assertEqual(
            {p.name for p in files.iterdir()},
            {"expected.jsonl", "actual.jsonl", "summary.json"},
        )
        for side, row in zip(("expected", "actual"), delay.pair, strict=True):
            self.assertEqual(
                (files / f"{side}.jsonl").read_bytes(), json_bytes(row) + b"\n"
            )

    def test_native_export_matches_python_movement_and_distinct_creation_keys(self):
        # Check both release commands against independently integrated Python
        # motion, including the empty suffix. The test does not load a long file.
        s = self.study
        for opening, workers in ((230, 1), (231, 2)):
            reference = Trial(
                42,
                mode="solo",
                requests=demand(42),
                length=LENGTH,
                rear_exit=True,
                stop_x=STOP_X,
                open_step=opening,
                record_yields=True,
                record_brakes=True,
                optional_horizon=LENGTH,
            )
            with tempfile.TemporaryDirectory() as folder:
                config = Path(folder) / "plan.json"
                config.write_bytes(json_bytes(plan(42, 1, opening == 231)))
                with subprocess.Popen(
                    [s.exe, config, "--stream", str(workers)],
                    stdout=subprocess.PIPE,
                    creationflags=WINDOW,
                ) as proc:
                    assert proc.stdout is not None
                    for step in range(WAVE):
                        line = proc.stdout.readline()
                        row = json.loads(line)
                        self.assertEqual(json_bytes(row) + b"\n", line)
                        frame = reference.at(step)
                        sample = row["state"]["sample"]
                        self.assertEqual(row["tick"], step)
                        self.assertEqual(
                            (sample["city_tick"], row["substep"]), divmod(step, 12)
                        )
                        east = sample["east"]
                        self.assertEqual(
                            east["counts"]["queued"], frame["counts"]["queued"]
                        )
                        self.assertEqual(
                            east["events"],
                            frame["events"] if step <= reference.end else [],
                        )
                        for car, ref in zip(
                            east["vehicles"], frame["vehicles"], strict=True
                        ):
                            identity = entity_id(
                                42,
                                "vehicle",
                                (0, "east", ref["slot"]),
                                world="replay-approaches",
                            )
                            self.assertEqual(car["id"], identity)
                            for k in ref.keys() - {"id"}:
                                self.assertEqual(car[k], ref[k], (step, k))
                    self.assertEqual(proc.stdout.read(), b"")
                    self.assertEqual(proc.wait(timeout=10), 0)

    def test_reject_unknown_or_incompatible_commands_and_existing_directory(self):
        s = self.study
        original = (s.current.folder / "manifest.json").read_bytes()
        with tempfile.TemporaryDirectory() as d:
            invalid = Path(d) / "plan.json"
            invalid.write_bytes(b'{"seed":42,"seed":0}')
            for args in (
                (invalid, "--stream", "1"),
                (s.files["short"], "--stream", "3"),
                (s.files["short"], "--replay", s.files["double"], Path(d) / "mismatch"),
                (s.files["short"], "--replay", s.files["short"], s.current.folder),
            ):
                result = subprocess.run(
                    [s.exe, *args],
                    check=False,
                    capture_output=True,
                    timeout=20,
                    creationflags=WINDOW,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(result.stdout)
            self.assertFalse((Path(d) / "mismatch").exists())
        self.assertEqual(original, (s.current.folder / "manifest.json").read_bytes())
        for args in ((True, 2), (42, 0), (42, 4097)):
            with self.assertRaises(ValueError):
                plan(*args)
        with self.assertRaises(ValueError):
            plan(42, 2, 1)  # pyright: ignore[reportArgumentType] — invalid input probe

    def test_actual_sparse_recording_each_mode_and_fault_reproduction(self):
        s = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(s, folder)
            saved = []
            try:
                for key in MODES:
                    p.select(key)
                    trace = p.trace
                    assert trace.turn_path is not None
                    saved.append((trace, trace.turn_path.read_bytes()))
                    p.speed = 4
                    for phase, at in s.holds.items():
                        if at:
                            p.play()
                            p.advance()
                        self.assertFalse(p.running)
                        self.assertEqual(
                            (p.step, p.payload()["stream"]["phase"]), (at, phase)
                        )
                    self.assertTrue(p.complete)
                    self.assertEqual(trace.turn_path.read_bytes(), saved[-1][1])
                    result = s.verify(trace.turn_path)
                    self.assertEqual(result["passed"], key != "delayed")
                    self.assertTrue(result["reproduced"])
                    self.assertEqual(result["preview_matches"], len(s.current.rows))
                    p.seek(p.step - 1)
                    self.assertFalse(p.complete)
                    p.seek(p.end)
                    p.play()
                    self.assertTrue(trace.closed)
                    self.assertEqual(p.trace.session_id, trace.session_id)
                    self.assertNotEqual(p.trace.run_id, trace.run_id)
            finally:
                p.close()
            for trace, data in saved:
                self.assertEqual(
                    data, b"".join(json_bytes(r) + b"\n" for r in records(trace.path))
                )
            altered = Path(folder) / "truncated.jsonl"
            altered.write_bytes(saved[-1][1][:-1])
            proof = s.verify(altered)
            self.assertFalse(proof["passed"])
            self.assertTrue(proof["preview_error"])

    def test_clicks_and_checkpoint_vocabulary(self):
        s = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(s, folder)
            try:
                trace = p.trace
                reader = PlaytestReader(Path(folder), trace.session_id)
                self.assertIn("stream_step=0", " ".join(reader.poll()))
                log = ClickLog(Path(folder), trace.session_id)
                run, state = _snapshot(SimpleNamespace(p=p), "stream", trace.run_id)
                for label in (
                    *LABELS.values(),
                    *CASES.values(),
                    "Restore",
                    "Check replay",
                ):
                    action = _label(label)
                    assert action is not None
                    log.emit(
                        run_id=run,
                        demo="stream",
                        surface="main",
                        button=1,
                        x=1,
                        y=2,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(folder), trace.session_id).poll())
                p.verified({**s.current.result, "reproduced": True})
                self.assertIn("stream_verified=1", " ".join(reader.poll()))
                self.assertFalse(
                    safe_fields(
                        {
                            "mode": "unknown",
                            "phase": "file",
                            "kept": -1,
                            "changed": True,
                        }
                    )
                )
                with self.assertRaises(ValueError):
                    p.select("invalid")
                self.assertFalse(p.trace.closed)
            finally:
                p.close()
