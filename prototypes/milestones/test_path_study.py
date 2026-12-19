"""End-to-end selection, legal access, queue accounting and deterministic playback."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from path_demo import PathWindow, display_frame
from path_playback import Playback
from path_rules import SOUTH
from path_study import Study, check, route_measures
from playtest_events import PlaytestReader


class PathStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study()

    def test_preview_matches_routes_and_history_explains_replan(self):
        for side in ("north", "south"):
            for bypass in (True, False):
                s = Study(42, side, bypass)
                self.assertEqual(s.base.requests, s.candidate.requests)
                self.assertEqual(len(s.paths), 1 + int(bypass))
                self.assertEqual(s.history_free, s.direct[1:])
                self.assertEqual(s.with_entry, s.alternate[1:] if bypass else None)
                for key, pair in s.movements.items():
                    matching = [
                        o
                        for o in s.candidate.outcomes.values()
                        if (o["entry"], o["exit"]) == pair
                    ]
                    self.assertTrue(matching)
                    for out in matching:
                        if key == "return" and not bypass:
                            self.assertIsNone(s.preview[key])
                            self.assertEqual(out["status"], "unserved")
                            self.assertFalse(out["path"])
                        else:
                            self.assertEqual(out["status"], "completed")
                            self.assertEqual(tuple(out["path"]), s.preview[key])
                            self.assertTrue(s.network.legal(tuple(out["path"]), s.bans))
                if bypass:
                    probe = s.candidate.outcomes[s.probe]
                    self.assertEqual(tuple(probe["planned"]), s.direct)
                    frame = s.candidate.at(s.replan)
                    event = next(
                        e
                        for e in frame["events"]
                        if e["event"] == "replan" and e["slot"] == s.probe
                    )
                    self.assertEqual(event["history"], [s.direct[0]])
                    self.assertEqual(tuple(event["plan"]), s.with_entry)

    def test_path_totals_and_nonadditive_delay(self):
        s = self.study
        self.assertEqual(s.direct, SOUTH)
        self.assertEqual(s.groups["return"][1]["detours"], 4)
        for arm in (s.base, s.candidate):
            rows = route_measures(arm)
            counts = arm.at(arm.end)["counts"]
            self.assertEqual(sum(g["waiting"] for g in rows), counts["waiting"])
            self.assertEqual(sum(g["requested"] for g in rows), 56)
            self.assertEqual(sum(g["completed"] for g in rows), 56)
            self.assertEqual(
                counts["waiting"], sum(f["counts"]["queued"] for f in arm.frames)
            )
            self.assertGreater(counts["spillback"], 0)
            self.assertTrue(
                any(
                    len(
                        {
                            arm.outcomes[v["slot"]]["exit"]
                            for v in f["vehicles"]
                            if v["link"] == "ba" and not v["crossing"]
                        }
                    )
                    > 1
                    for f in arm.frames
                )
            )
        self.assertNotEqual(
            s.groups["return"][1]["mean"], s.groups["through"][1]["mean"]
        )

    def test_actual_playback_matches_headless_after_seeking(self):
        s = self.study
        with TemporaryDirectory() as tmp:
            p = Playback(s, tmp)
            assert p.session is not None
            reader = PlaytestReader(Path(tmp), p.session)
            for applied in (False, True):
                if applied:
                    p.start(s, True)
                p.toggle()
                p.seek(s.end, guided=True)
                self.assertEqual(p.tick, s.replan)
                self.assertFalse(p.running)
                self.assertIn("current_probe_replan_tick", reader.poll()[-1])
                p.seek(0)
                p.seek(s.end)
                self.assertTrue(p.complete)
                self.assertIsNone(p.trace.turn_error)
                assert p.trace.turn_path is not None
                self.assertEqual(
                    p.trace.turn_path.read_bytes(), b"".join(s.turns(applied))
                )
                self.assertIn("current_completed=56", reader.poll()[-1])
            n = check(s)
            self.assertEqual(n, s.base.end + s.candidate.end + 2)
            p.record_check(n)
            self.assertIn(f"path_matched={n}", reader.poll()[-1])
            p.record_check(None)
            self.assertIn("path_verified=0", reader.poll()[-1])

    def test_mismatch_evidence(self):
        with TemporaryDirectory() as tmp:
            s = Study()
            s.candidate.frames[11]["counts"]["queued"] = -1
            with self.assertRaisesRegex(ValueError, "ban tick 11"):
                check(s, evidence=tmp)
            (folder,) = Path(tmp).iterdir()
            rows = [
                json.loads((folder / name).read_bytes())
                for name in ("reference.jsonl", "candidate.jsonl")
            ]
            self.assertEqual([r["tick"] for r in rows], [11, 11])
            self.assertNotEqual(*rows)

    def test_render_interpolation_preserves_committed_frames(self):
        arm = self.study.candidate
        for k in range(arm.end):
            frame = arm.at(k)
            now = {v["slot"]: v for v in frame["vehicles"]}
            after = {v["slot"]: v for v in arm.at(k + 1)["vehicles"]}
            mid = display_frame(arm, k, 0.5)
            self.assertEqual(len(mid["vehicles"]), len(now))
            for v in mid["vehicles"]:
                a = now[v["slot"]]
                b = after.get(v["slot"])
                self.assertIsNot(v, a)
                self.assertEqual(v["link"], a["link"])
                self.assertLessEqual(a["progress"], v["progress"])
                self.assertLessEqual(v["progress"], 1)
                if b and a["link"] == b["link"] and a["crossing"] == b["crossing"]:
                    self.assertAlmostEqual(
                        v["progress"], (a["progress"] + b["progress"]) / 2
                    )

    def test_entry_exit_selection_and_edit_reset(self):
        with TemporaryDirectory() as tmp:
            ui = PathWindow.__new__(PathWindow)
            ui.study = self.study
            ui.p = Playback(ui.study, tmp)
            self.addCleanup(ui.p.finish, "window_close")
            ui.draw = Mock()
            ui.timer = None
            ui.pending = None
            ui.select_gate("n_in")
            ui.select_gate("s_out")
            self.assertEqual(ui.pending, "n_in")
            self.assertEqual(ui.study.side, "south")
            ui.select_gate("n_out")
            self.assertEqual(ui.study.side, "north")
            self.assertFalse(ui.p.applied)
            ui.replace(ui.study, True)
            ui.p.seek(15)
            ui.toggle_bypass()
            self.assertEqual(ui.p.tick, 0)
            self.assertTrue(ui.p.applied)
            self.assertGreater(ui.p.current["counts"]["unserved"], 0)
            ui.p.finish("window_close")

    def test_follow_independent_turns_and_through_without_changing_rule(self):
        with TemporaryDirectory() as tmp:
            s = self.study
            ui = PathWindow.__new__(PathWindow)
            ui.study = s
            ui.p = Playback(s, tmp)
            ui.p.start(s, True)
            ui.timer = None
            ui.map = Mock()
            ui.draw = Mock()
            try:
                for key in ("first", "second", "through", "opposite", "return"):
                    ui.follow(key)
                    ui.draw_map(ui.p.current)
                    _, path, bypass, entry, exit, restricted, slot = (
                        ui.map.draw.call_args.args
                    )
                    self.assertEqual(slot, s.probes[key])
                    self.assertEqual((entry, exit), s.movements[key])
                    self.assertTrue(ui.p.applied)
                    self.assertEqual(restricted, key == "return")
                    self.assertEqual(bypass, s.alternate if restricted else ())
                    if not restricted:
                        self.assertEqual(
                            path, tuple(s.candidate.outcomes[slot]["path"])
                        )
                    self.assertIn(ui.p.median_tick, ui.p.holds)
                ui.p.seek(s.end)
                assert ui.p.trace.turn_path is not None
                self.assertEqual(
                    ui.p.trace.turn_path.read_bytes(), b"".join(s.turns(True))
                )
            finally:
                ui.p.finish("window_close")
