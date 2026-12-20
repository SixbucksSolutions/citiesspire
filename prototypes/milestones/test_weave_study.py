"""Check the paired witness, route accounting, and first-difference evidence."""

import json
import tempfile
import unittest
from math import dist
from pathlib import Path

from sim_identity import json_bytes
from weave_demo import SCALE, point
from weave_playback import Playback
from weave_study import CASES, Study, verify


class WeaveStudyTests(unittest.TestCase):
    def test_drawn_paths_stay_continuous_over_both_branches(self):
        study = Study()
        for key, trial in study.trials.items():
            last = {}
            for frame in trial.frames:
                for car in frame["vehicles"]:
                    slot = car["slot"]
                    if slot in last:
                        self.assertLessEqual(
                            dist(point(car), last[slot]), SCALE * car["speed"] + 1e-6
                        )
                    last[slot] = point(car)
            if key == "closed":
                self.assertEqual(last[0][1], last[1][1])
            else:
                self.assertGreater(last[0][1], last[1][1])

    def test_only_one_arrival_moves_and_the_same_driver_faces_both_gaps(self):
        study = Study()
        a, b = study.trials.values()
        self.assertEqual(study.arrivals, {"open": 0, "closed": 1})
        for left, right in zip(a.requests, b.requests, strict=True):
            changes = {k for k in left if left[k] != right[k]}
            self.assertEqual(
                changes, {"arrival", "created_substep"} if left["slot"] == 2 else set()
            )
        self.assertEqual(a.holds[0]["step"], b.holds[0]["step"])
        for metric in ("x", "speed", "following_gap", "front_slot", "front_required"):
            self.assertEqual(a.holds[0][metric], b.holds[0][metric])
        self.assertGreater(a.holds[0]["front_gap"], a.holds[0]["front_required"])
        self.assertLess(b.holds[0]["front_gap"], b.holds[0]["front_required"])
        self.assertTrue(all(not h["safe"] for h in b.holds if h["eligible"]))
        self.assertLessEqual(b.holds[-2]["x"], b.cutoff)
        self.assertGreater(b.holds[-1]["x"], b.cutoff)
        self.assertFalse(b.holds[-1]["eligible"])
        for key in CASES:
            t = study.trials[key]
            for v in study.probes[key][: study.holds["decision"]]:
                self.assertIsNone(v["last_test"])
            self.assertEqual(
                study.probes[key][-1]["brake_events"], t.outcomes[0]["braking"]
            )
            self.assertEqual(
                t.outcomes[0]["branch"], "exit" if key == "open" else "through"
            )
            self.assertEqual(t.outcomes[2]["branch"], "exit")
            self.assertEqual(t.outcomes[1]["branch"], "through")
        self.assertTrue(study.payload(study.holds["cutoff"])["open_dual"])
        self.assertFalse(study.payload(study.holds["cutoff"])["closed_dual"])

    def test_drained_side_never_repeats_departure_or_moves_across_the_split(self):
        study = Study()
        rows = [json.loads(line)["state"]["sample"] for line in study.turns()]
        self.assertEqual(len(rows), study.end + 1)
        for key in CASES:
            with self.subTest(key=key):
                side = [f[key] for f in rows]
                forked = {}
                finished = set()
                for step, frame in enumerate(side):
                    self.assertEqual(frame["step"], step)
                    for event in frame["events"]:
                        slot = event["slot"]
                        if event["event"] == "fork":
                            self.assertNotIn(slot, forked)
                            forked[slot] = event["lane"]
                        if event["event"] == "complete":
                            self.assertIn(slot, forked)
                            self.assertNotIn(slot, finished)
                            finished.add(slot)
                    for vehicle in frame["vehicles"]:
                        slot = vehicle["slot"]
                        self.assertNotIn(slot, finished)
                        if slot in forked:
                            self.assertEqual(vehicle["lanes"], [forked[slot]])
                    self.assertEqual(frame["counts"]["completed"], len(finished))
                self.assertEqual(finished, {0, 1, 2})
                self.assertEqual(forked[0], 2 if key == "open" else 1)
                self.assertEqual(sum("outcomes" in f for f in side), 1)
                self.assertEqual(side[-1]["vehicles"], [])
        with self.assertRaises(ValueError):
            study.sample(-1)

    def test_window_export_and_headless_replay_agree_at_every_hold(self):
        study = Study()
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(study, folder)
            try:
                p.speed = 4
                for phase, step in study.holds.items():
                    p.play()
                    for _ in range(study.end + 1):
                        if not p.running:
                            break
                        p.advance()
                    self.assertFalse(p.running)
                    self.assertEqual(p.step, step)
                    self.assertEqual(p.payload()["weave"]["phase"], phase)
                path = p.trace.turn_path
                assert path is not None
                original = path.read_bytes()
                self.assertEqual(original, b"".join(Study().turns()))
                proof = verify(study.seed, path)
                self.assertEqual(
                    proof,
                    {"passed": True, "matched": study.end + 1, "total": study.end + 1},
                )
                p.verified(proof)
                p.seek(study.holds["decision"])
                self.assertEqual(path.read_bytes(), original)
                self.assertTrue(p.payload()["weave"]["open_dual"])
            finally:
                p.close()

    def test_first_bad_gap_and_truncated_recording_are_retained(self):
        study = Study()
        step = study.holds["decision"]
        lines = list(study.turns())
        altered = json.loads(lines[step])
        altered["state"]["sample"]["closed"]["driver"]["last_test"]["front_gap"] = 0
        bad = json_bytes(altered) + b"\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "test.jsonl")
            path.write_bytes(b"".join(lines[:step] + [bad]))
            failure = verify(study.seed, path, directory=folder)
            self.assertFalse(failure["passed"])
            self.assertEqual(failure["matched"], step)
            evidence = Path(failure["difference"]["evidence"])
            self.assertEqual((evidence / "reference.jsonl").read_bytes(), bad)
            self.assertEqual((evidence / "candidate.jsonl").read_bytes(), lines[step])
            path.write_bytes(b"".join(lines[:-1]))
            failure = verify(study.seed, path, directory=folder)
            self.assertFalse(failure["passed"])
            self.assertEqual(failure["matched"], study.end)
