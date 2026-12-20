"""End-to-end counterfactual, exact paired stream and saved-run replay."""

import itertools
import json
import shutil
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import native_leader
from choice_flow import GAP, PythonLookup
from handoff_workers import Team
from loop_study import Run
from passing_demo import PassingWindow, brake_events
from passing_playback import Playback
from passing_study import Pair, Study, cross_check, paired_trips, stops, vehicle
from passing_telemetry import safe_fields
from sim_identity import json_bytes


class PairTests(unittest.TestCase):
    def test_one_controlled_input_and_no_effect_before_claim(self):
        off = Pair(42, False, PythonLookup)
        on = Pair(42, True, PythonLookup)
        self.assertEqual(off.base.trial.frames, off.current.trial.frames)
        self.assertEqual(off.base.trial.frames, on.base.trial.frames)
        self.assertEqual(off.effects["net_saved"], 0)
        self.assertEqual(off.setup()["demand"], on.setup()["demand"])
        self.assertEqual(off.setup()["layout"], on.setup()["layout"])
        self.assertEqual(
            on.setup()["inputs"]["baseline"], off.setup()["inputs"]["candidate"]
        )
        self.assertFalse(on.setup()["inputs"]["baseline"]["allow_pass"])
        self.assertTrue(on.setup()["inputs"]["candidate"]["allow_pass"])
        self.assertEqual(on.base.trial.frames[:306], on.current.trial.frames[:306])
        self.assertEqual(on.base.trial.outcomes[0]["travel"], 375)
        self.assertEqual(on.current.trial.outcomes[0]["travel"], 346)
        self.assertEqual([r["saved"] for r in on.effects["trips"]], [29, 0, 10, 10, 10])
        self.assertEqual(on.effects["net_saved"], 59)
        self.assertEqual(on.effects["others_saved"], 30)
        self.assertEqual(
            brake_events(on.current),
            brake_events(on.base) + [(367, 2), (373, 3), (384, 4)],
        )
        self.assertEqual(on.base.trial.frames[-1]["counts"]["waiting"], 573)
        self.assertEqual(on.current.trial.frames[-1]["counts"]["waiting"], 573)

    def test_two_lanes_clearance_and_release(self):
        run = Run(PythonLookup(), allow_pass=True)
        self.assertEqual(
            stops(run),
            {
                "queue": 158,
                "merge": 266,
                "ready": 305,
                "claim": 306,
                "dual": 329,
                "release": 353,
                "brake": 367,
                "alongside": 381,
                "exit": 395,
            },
        )
        for i, f in enumerate(run.trial.frames):
            for lane in (1, 2, 3):
                occupants = sorted(
                    (v for v in f["vehicles"] if lane in v["lanes"]),
                    key=lambda c: c["x"],
                )
                for rear, front in itertools.pairwise(occupants):
                    self.assertGreaterEqual(
                        front["x"] - front["length"] - rear["x"], GAP - 1e-6
                    )
            if 266 <= i < 395:
                car = vehicle(f)
                assert car is not None
                self.assertEqual(
                    car["lanes"], [2] if i < 306 else [2, 1] if i < 353 else [1]
                )
        self.assertEqual(run.exits[0], 395)
        self.assertEqual(run.exits[1], 414)

    def test_mismatch_or_missing_trip_is_never_counted_as_a_gain(self):
        p = Pair(42, True, PythonLookup)
        a, b = p.base.trial, p.current.trial
        b.outcomes[0].update(travel=None, status="unfinished")
        result = paired_trips(a, b)
        self.assertEqual(
            (result["paired"], result["unfinished"], result["net_saved"]), (4, 1, 30)
        )
        self.assertIsNone(result["focus_saved"])
        b.outcomes[1]["id"] = a.outcomes[2]["id"]
        with self.assertRaisesRegex(ValueError, "identity"):
            paired_trips(a, b)
        b.requests[0]["profile"]["cooldown"] += 1
        with self.assertRaisesRegex(ValueError, "preferences"):
            paired_trips(a, b)
        self.assertEqual(
            safe_fields({"focus_saved": -8, "others_saved": -1}),
            {"focus_saved": -8, "others_saved": -1},
        )

    def test_final_sample_is_independent_and_shorter_run_has_no_repeated_exits(self):
        p = Pair(7, True, PythonLookup)
        samples = [json.loads(row)["state"]["sample"] for row in p.turns()]
        self.assertEqual(len(samples), 455)
        self.assertEqual(samples[444]["candidate"]["counts"]["completed"], 5)
        self.assertTrue(all(f["candidate"] is None for f in samples[445:]))
        self.assertEqual(samples[-1]["effects"], p.effects)
        p.sample(p.end)["effects"]["trips"].clear()
        self.assertEqual(len(p.effects["trips"]), 5)
        for bad in (-1, True, 455):
            with self.assertRaises(ValueError):
                p.sample(bad)

    def test_earliest_query_mismatch_even_when_bytes_are_unchanged(self):
        p = Pair(42, True, PythonLookup)
        q = Pair(42, True, PythonLookup)
        for run, i in ((p.base, 90), (p.current, 0)):
            run.queries[i] = replace(run.queries[i], leader=999)
        with tempfile.TemporaryDirectory() as root:
            result = cross_check(p, q, root)
            self.assertFalse(result["passed"])
            self.assertEqual(result["matched"], 455)
            first = result["first"]
            assert first is not None
            self.assertEqual(
                (first["step"], first["arm"], first["stage"]), (0, "candidate", "query")
            )
            self.assertTrue((Path(first["evidence"]) / "candidate.jsonl").exists())


@unittest.skipUnless(shutil.which("rustc"), "Rust toolchain required")
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.off, cls.on = (
            Study(42, enabled=mode, directory=cls.folder.name) for mode in (False, True)
        )

    def test_heads_agree_across_lookup_and_worker_counts(self):
        for s, count in ((self.off, 10294), (self.on, 10073)):
            self.assertTrue(s.result["passed"])
            self.assertEqual(s.result["matched_queries"], count)
            direct = Pair(42, s.enabled, PythonLookup)
            self.assertEqual(list(direct.turns()), list(s.turns()))
            for n in (1, 2):
                with Team(n) as team:
                    r = Run(
                        native_leader.build().lookup(),
                        allow_pass=s.enabled,
                        dispatcher=team,
                    )
                self.assertEqual(list(r.turns()), list(s.current.turns()))
                self.assertEqual(r.queries, s.current.queries)
                self.assertFalse(team.owners)
        self.assertNotEqual(next(self.off.turns()), next(self.on.turns()))

    def test_real_playback_repeat_and_first_differing_lane(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(self.off, folder)
            try:
                old = p.trace
                p.select(self.on)
                self.assertEqual(p.trace.session_id, old.session_id)
                self.assertNotEqual(p.trace.run_id, old.run_id)
                self.assertFalse(p.running)
                p.speed = 4
                for phase, stop in self.on.holds.items():
                    p.play()
                    for _ in range(self.on.end + 1):
                        if not p.running:
                            break
                        p.advance()
                    self.assertFalse(p.running)
                    self.assertEqual(p.step, stop)
                    self.assertEqual(p.payload()["passing"]["phase"], phase)
                path = p.trace.turn_path
                assert path is not None
                original = path.read_bytes()
                self.assertEqual(original, b"".join(self.on.turns()))
                check = self.on.verify(path)
                self.assertTrue(check["passed"])
                p.verified(check)
                self.assertEqual(original, path.read_bytes())
                lines = original.splitlines(keepends=True)
                row = json.loads(lines[306])
                row["state"]["sample"]["candidate"]["vehicles"][0]["lanes"] = [1]
                lines[306] = json_bytes(row) + b"\n"
                damaged = Path(folder) / "damaged.jsonl"
                damaged.write_bytes(b"".join(lines[:-1]))
                fault = self.on.verify(damaged)
                self.assertFalse(fault["passed"])
                first = fault["first"]
                assert first is not None
                self.assertEqual((first["record"], first["tick"]), (307, 306))
                self.assertEqual(
                    first["field"], "state.sample.candidate.vehicles[0].lanes.length"
                )
                self.assertEqual(
                    (Path(first["evidence"]) / "candidate.jsonl").read_bytes(),
                    lines[306],
                )
                self.assertEqual(original, path.read_bytes())
            finally:
                p.close()

    def test_unavailable_cannot_leave_success_visible(self):
        w = PassingWindow.__new__(PassingWindow)
        w.timer = None
        w.study = self.on
        with tempfile.TemporaryDirectory() as root:
            w.p = Playback(self.on, root)
            try:
                w.proof = deepcopy(self.on.result)
                with (
                    patch.object(w, "draw"),
                    patch.object(self.on, "verify", side_effect=OSError),
                ):
                    w.check()
                assert w.proof is not None
                self.assertFalse(w.proof["passed"])
                self.assertTrue(w.proof["unavailable"])
            finally:
                w.p.close()
