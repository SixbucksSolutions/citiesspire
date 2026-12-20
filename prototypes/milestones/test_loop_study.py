"""Exercise the live compiled lookup, turn export, and failure evidence."""

import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from choice_flow import PythonLookup
from loop_flow import OPEN_STEP
from loop_playback import Playback
from loop_study import Run, Study, compare


class LoopRecordTests(unittest.TestCase):
    def test_exit_ledger_and_brakes_survive_projection(self):
        run = Run(PythonLookup())
        turns = [json.loads(t) for t in run.turns()]
        self.assertEqual(len(turns), run.end + 1)
        self.assertEqual(turns[0]["setup"]["inputs"]["open_step"], OPEN_STEP)
        seen = {}
        for step, turn in enumerate(turns):
            self.assertEqual(turn["tick"], step)
            frame = turn["state"]["sample"]
            self.assertEqual(frame["closed"], step < OPEN_STEP)
            for event in frame["events"]:
                if event["event"] == "complete":
                    self.assertNotIn(event["slot"], seen)
                    seen[event["slot"]] = step
            self.assertEqual({e["slot"]: e["step"] for e in frame["exits"]}, seen)
            self.assertEqual(len(frame["exits"]), frame["counts"]["completed"])
        self.assertEqual(seen, run.exits)
        final = turns[-1]["state"]["sample"]
        self.assertEqual(final["counts"]["brake_events"], 5)
        self.assertEqual(
            {e["id"] for e in final["exits"]}, {r["id"] for r in run.trial.requests}
        )
        for o in final["outcomes"]:
            self.assertEqual(o["status"], "completed")
            self.assertEqual(o["brake_events"], 1)
        self.assertEqual(list(run.turns()), list(Run(PythonLookup()).turns()))

    def test_first_difference_in_actual_step_order(self):
        a, b = Run(PythonLookup()), Run(PythonLookup())
        with tempfile.TemporaryDirectory() as root:
            query = b.queries[-1]
            b.queries[-1] = replace(query, leader=-99)
            result = compare(a, b, root)
            self.assertFalse(result["passed"])
            self.assertEqual(result["matched"], result["total"])
            first = result["first_difference"]
            self.assertEqual(
                (first["step"], first["stage"], first["field"]),
                (query.step, "query", "leader"),
            )
            b.trial.frames[10]["counts"]["waiting"] += 1
            first = compare(a, b, root)["first_difference"]
            self.assertEqual(
                (first["step"], first["stage"], first["field"]),
                (10, "turn", "state.sample.counts.waiting"),
            )
            folder = Path(first["evidence"])
            self.assertEqual(
                (folder / "reference.jsonl").read_bytes(), list(a.turns())[10]
            )
            self.assertEqual(
                (folder / "candidate.jsonl").read_bytes(), list(b.turns())[10]
            )

    @unittest.skipUnless(
        shutil.which("rustc"), "Rust toolchain required for native comparison"
    )
    def test_two_backends_and_recorded_playback(self):
        with tempfile.TemporaryDirectory() as root:
            study = Study(directory=root)
            self.assertTrue(study.result["passed"])
            self.assertEqual(study.python.report(), study.rust.report())
            self.assertEqual(study.python.queries, study.rust.queries)
            self.assertTrue(study.python.queries)
            self.assertEqual(study.result["matched_queries"], len(study.python.queries))
            reference = b"".join(study.python.turns())
            self.assertEqual(reference, b"".join(study.rust.turns()))
            self.assertEqual(study.result["matched"], study.end + 1)
            self.assertNotIn(b"session_", reference)
            self.assertNotIn(b"backend", reference)
            playback = Playback(study, root)
            try:
                original = playback.trace.turn_path
                self.assertEqual(study.payload(0)["truck_exit"], -1)
                playback.speed = 4
                for key, step in study.holds.items():
                    playback.play()
                    for _ in range(study.end + 1):
                        if not playback.running:
                            break
                        playback.advance()
                    self.assertFalse(playback.running)
                    self.assertEqual(playback.step, step)
                    self.assertEqual(playback.payload()["loop"]["phase"], key)
                self.assertEqual(
                    playback.payload()["loop"]["car_exit"], study.python.exits[0]
                )
                playback.play()
                self.assertNotEqual(original, playback.trace.turn_path)
                self.assertEqual(playback.step, 0)
                self.assertTrue(playback.running)
            finally:
                playback.close()
            assert original is not None and playback.trace.turn_path is not None
            self.assertEqual(original.read_bytes(), reference)
            self.assertEqual(playback.trace.turn_path.read_bytes(), reference)
