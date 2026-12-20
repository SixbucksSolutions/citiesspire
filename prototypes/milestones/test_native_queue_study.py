"""Cross-language execution and frame checks for the standalone queue."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fixture_format import FIXTURES, read
from fixture_lab import REFERENCE, generate, manifest, run
from intake_study import build
from motion import STEPS, TrafficFlow
from native_queue_playback import Playback
from native_queue_study import FOCUS, QUEUE, Study, compare, native, reference
from sim_identity import json_bytes


@unittest.skipUnless(shutil.which("cargo"), "Rust toolchain required")
class QueueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = build()
        cls.study = Study(executable=cls.exe)

    def test_exact_accepted_horizon_and_separate_drain(self):
        base = native(self.exe)
        self.assertEqual(len(base), 60)
        self.assertEqual(manifest(base), read(REFERENCE)["queue"])
        self.assertEqual(base, list(run(generate("queue"))))
        self.assertEqual(base, self.study.lines[:60])
        self.assertTrue(self.study.result["passed"])
        self.assertEqual(self.study.result["matched"], 100)
        self.assertEqual(self.study.records[59]["state"]["counters"]["waiting"], 78)
        live = set()
        finished = set()
        for tick, row in enumerate(self.study.records, 1):
            state = row["state"]
            self.assertEqual(row["tick"], tick)
            if tick > 60:
                self.assertFalse(state["arrivals"])
            for trip in state["arrivals"]:
                self.assertNotIn(trip["id"], live | finished)
                live.add(trip["id"])
            for exit_row in state["exits"]:
                live.remove(exit_row["id"])
                finished.add(exit_row["id"])
            self.assertEqual(live, {v["id"] for v in state["vehicles"]})
            self.assertEqual(len(live), len(state["vehicles"]))
            self.assertEqual(len(finished), state["road_stats"]["completed"])
        self.assertFalse(live)
        self.assertEqual(len(finished), 148)

    def test_every_native_movement_sample_against_the_reference(self):
        original = TrafficFlow.advance
        frames = []

        def capture(flow, *args, **kwargs):
            crossing = original(flow, *args, **kwargs)
            frames.extend(flow.frames[1:])
            return crossing

        with patch.object(TrafficFlow, "advance", capture):
            lines = list(reference(generate("queue")))
        self.assertEqual(lines, self.study.lines)
        self.assertEqual(len(frames), self.study.end)
        for step, sample in enumerate(frames, 1):
            frame = self.study.frames[step]
            expected = sorted(
                (b.trip.slot, road, b.front, b.speed, b.entering_from)
                for road, b in sample.bodies.values()
            )
            actual = [
                (v["slot"], v["road"], v["front"], v["speed"], v["entering_from"])
                for v in frame["vehicles"]
            ]
            self.assertEqual(expected, actual, step)
            self.assertEqual(sample.queued, frame["queued"], step)
            self.assertEqual(sample.outside, frame["offmap"], step)
            prior = 0 if step % STEPS == 1 else len(frames[step - 2].departures)
            self.assertEqual(
                [v.slot for v in sample.departures[prior:]], frame["departed"], step
            )

    def test_changed_inputs_and_boundary_ticks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "queue.json")
            for after in (1, 4, 5, 44, 59):
                with self.subTest(after=after):
                    doc = generate("queue")
                    doc["body"]["inputs"]["commands"][2]["after_tick"] = after
                    path.write_bytes(json_bytes(doc))
                    lines = native(self.exe, path, drain=True)
                    self.assertEqual(lines, list(reference(doc)))
                    self.assertNotIn(
                        "freeway", json.loads(lines[after - 1])["state"]["built"]
                    )
                    self.assertIn("freeway", json.loads(lines[after])["state"]["built"])
                    self.assertFalse(json.loads(lines[-1])["state"]["vehicles"])

    def test_rejects_wrong_case_bad_input_and_existing_motion_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "taken")
            path.write_bytes(b"original")
            for source, extra in (
                (FIXTURES / "merge.json", []),
                (path, []),
                (QUEUE, ["--motion", path]),
            ):
                proc = subprocess.run(
                    [self.exe, source, "--queue", *extra],
                    check=False,
                    capture_output=True,
                )
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse(proc.stdout)
                self.assertEqual(path.read_bytes(), b"original")

    def test_window_playback_replays_actual_native_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(self.study, folder)
            try:
                p.speed = 4
                for phase, step in self.study.holds.items():
                    p.play()
                    for _ in range(self.study.end + 1):
                        if not p.running:
                            break
                        p.advance()
                    self.assertFalse(p.running)
                    self.assertEqual(p.step, step)
                    self.assertEqual(p.payload()["native_queue"]["phase"], phase)
                self.assertIn(
                    FOCUS, self.study.frames[self.study.holds["exit"]]["departed"]
                )
                self.assertEqual(
                    self.study.payload(self.study.holds["gate"])["vehicle_speed"], 0
                )
                path = p.trace.turn_path
                assert path is not None
                before = path.read_bytes()
                self.assertEqual(before, b"".join(self.study.lines))
                result = self.study.verify(path)
                self.assertTrue(result["passed"])
                p.verified(result)
                self.assertEqual(path.read_bytes(), before)
            finally:
                p.close()

    def test_first_divergence_retained(self):
        with tempfile.TemporaryDirectory() as folder:
            lines = self.study.lines.copy()
            changed = json.loads(lines[39])
            changed["state"]["counters"]["queued"] += 1
            lines[39] = json_bytes(changed) + b"\n"
            lines.pop()
            result = compare(self.study.lines, lines, directory=folder)
            self.assertFalse(result["passed"])
            first = result["first"]
            assert first is not None
            self.assertEqual(first["tick"], 40)
            self.assertEqual(first["field"], "state.counters.queued")
            evidence = Path(first["evidence"])
            self.assertEqual(
                (evidence / "reference.jsonl").read_bytes(), self.study.lines[39]
            )
            self.assertEqual((evidence / "candidate.jsonl").read_bytes(), lines[39])
            self.assertFalse(compare(lines, lines[:-1], directory=folder)["passed"])
            self.assertFalse(compare(lines, [b"corrupt"], directory=folder)["passed"])
