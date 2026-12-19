"""Matched signal runs, previews, trace replay and per-approach checks."""

import json
import tempfile
import unittest
from pathlib import Path

from playtest_events import PlaytestReader
from signal_playback import SignalPlayback, at_b
from signal_study import CYCLE, HORIZON, STEPS, SignalRun, Timing, approach_rows, totals
from sim_identity import json_bytes
from turn_export import records


class SignalStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auto = SignalRun(42)
        cls.shifted = SignalRun(42, Timing(10))

    def test_plan_guard_includes_wrap_and_all_offsets(self):
        for offset in range(CYCLE):
            for duration in range(5, 13):
                plan = Timing(offset, duration)
                if duration < 11:
                    self.assertIsNone(plan.conflict())
                else:
                    conflict = plan.conflict()
                    assert conflict is not None
                    self.assertEqual(conflict[0], (offset + 11) % CYCLE)
                    with self.assertRaises(ValueError):
                        SignalRun(42, plan)
                for tick in range(CYCLE):
                    self.assertEqual(plan.greens(0, tick), Timing().greens(0, tick))
                    self.assertEqual(
                        plan.greens(1, tick),
                        Timing(0, duration).greens(1, tick - offset),
                    )
        for args in ((True, 9), (0, 4), (24, 9), (-1, 5), (1.5, 8), (0, 13)):
            with self.assertRaises(ValueError):
                Timing(*args)  # pyright: ignore[reportArgumentType] - exercise invalid types

    def test_only_green_can_enter_and_owner_clears(self):
        for run in (self.auto, self.shifted):
            observed_clearance = False
            for step, sample in enumerate(run.frames):
                for j, node in enumerate(sample["junctions"]):
                    self.assertEqual(
                        sample["greens"][j], run.timing.greens(j, step // STEPS)
                    )
                    owners = [v for v in node["vehicles"] if v["reserved"]]
                    self.assertLessEqual(len(owners), 1)
                    if not owners:
                        continue
                    owner = owners[0]
                    last = run.frames[step - 1]["junctions"][j]["owner"]
                    if last != owner["slot"]:
                        self.assertIn(owner["origin"], sample["greens"][j])
                    elif owner["origin"] not in sample["greens"][j]:
                        observed_clearance = True
            self.assertTrue(observed_clearance)

    def test_same_inputs_through_handoffs_and_at_every_step(self):
        self.assertEqual(self.auto.requests, self.shifted.requests)
        self.assertEqual(self.auto.nodes, self.shifted.nodes)
        self.assertEqual(len(self.auto.frames), HORIZON + 1)
        ids = {trip["id"] for group in self.auto.requests for trip in group}
        self.assertEqual(len(ids), 44)
        for a, b in zip(self.auto.frames, self.shifted.frames, strict=True):
            self.assertEqual(a["junctions"][0], b["junctions"][0])
            self.assertEqual(a["link"], b["link"])
            for f in (a, b):
                live = [
                    v["id"] for node in f["junctions"] for v in node["vehicles"]
                ] + [v["id"] for v in f["link"]]
                self.assertEqual(len(live), len(set(live)))
                self.assertTrue(ids.issuperset(live))
                rows = [row for _, row in approach_rows(f)]
                self.assertEqual(len(rows), 6)
                self.assertEqual(
                    f["completed"]
                    + len(f["link"])
                    + sum(r["unfinished"] + r["unserved"] for r in rows),
                    44,
                )
                self.assertAlmostEqual(
                    totals(f)["waiting"], sum(n["waiting"] for n in f["junctions"])
                )

    def test_lower_wait_does_not_imply_more_service(self):
        lead = self.auto.requests[0][0]["id"]
        self.assertAlmostEqual(at_b(self.auto, lead, HORIZON), 70 / STEPS)
        self.assertEqual(at_b(self.shifted, lead, HORIZON), 0)
        for run, completed, wait_steps, stops, spills in (
            (self.auto, 39, 11113, 99, 932),
            (self.shifted, 37, 10157, 91, 572),
        ):
            result = totals(run.frames[-1])
            self.assertEqual(result["completed"], completed)
            self.assertEqual(result["unfinished"], 44 - completed)
            self.assertEqual(result["waiting"], wait_steps / STEPS)
            self.assertEqual(result["stops"], stops)
            self.assertEqual(result["spillback"], spills / STEPS)

    def test_seeded_repeat_has_identical_substeps(self):
        second = SignalRun(42, Timing(10))
        for left, right in zip(self.shifted.frames, second.frames, strict=True):
            self.assertEqual(json_bytes(left), json_bytes(right))


class SignalPlaybackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.p = SignalPlayback(42, folder.name)
        self.addCleanup(self.p.finish, "window_close")
        self.reader = PlaytestReader(Path(folder.name), self.p.trace.session_id)

    def test_invalid_preview_and_discard_leave_run_untouched(self):
        p = self.p
        previous = p.run
        p.toggle()
        p.seek(12, guided=True)
        p.stage(Timing(14, 12))
        self.assertFalse(p.running)
        self.assertEqual(p.preview, 1)
        self.assertEqual(len(p.draft.greens(1, p.preview)), 2)
        with self.assertRaises(ValueError):
            p.apply()
        p.toggle()
        p.seek(HORIZON)
        self.assertEqual(p.step, 12)
        self.assertIs(p.run, previous)
        p.discard()
        self.assertFalse(p.dirty)
        self.assertIsNone(p.preview)
        self.assertEqual(p.sample, p.base.frames[12])

    def test_guided_seek_telemetry_and_rewind_are_reproducible(self):
        p = self.p
        self.assertEqual(p.align, Timing(10))
        p.toggle()
        p.seek(HORIZON, guided=True)
        self.assertEqual(p.step, p.handoff)
        self.assertIn(p.selected["id"], [v["id"] for v in p.sample["link"]])
        self.assertIn("current_transfers=1", self.reader.poll()[0])
        p.toggle()
        p.seek(HORIZON, guided=True)
        self.assertEqual(p.step, p.arrival)
        self.assertIn("signal_offset=0", self.reader.poll()[0])
        p.stage(p.align)
        p.apply()
        p.focus = 1
        p.seek(32)
        p.scrub(0)
        p.scrub(12)
        p.discard()
        p.seek(17)
        p.seek(HORIZON)
        first = p.trace
        self.assertTrue(first.closed)
        self.assertIsNone(first.turn_error)
        alerts = [n for _ in range(6) for n in self.reader.poll()]
        self.assertIn("current_completed=37", alerts[-1])
        self.assertIn("auto_completed=39", alerts[-1])
        self.assertIn("signal_probe=4", alerts[-1])
        p.toggle()
        self.assertEqual(p.focus, 0)
        p.seek(HORIZON)
        self.assertNotEqual(first.run_id, p.trace.run_id)
        self.assertEqual(first.session_id, p.trace.session_id)
        assert first.turn_path is not None and p.trace.turn_path is not None
        self.assertTrue(first.turn_path.read_bytes() == p.trace.turn_path.read_bytes())
        step = -1
        with first.turn_path.open("rb") as stream:
            for step, (line, record) in enumerate(
                zip(stream, records(first.path), strict=True)
            ):
                self.assertEqual(line, json_bytes(record) + b"\n")
                self.assertEqual(
                    divmod(step, STEPS), (record["tick"], record["substep"])
                )
                self.assertNotIn("signals", record)
                if step == 0:
                    self.assertEqual(json.loads(line)["setup"]["layout"]["offset"], 10)
        self.assertEqual(step, HORIZON)
