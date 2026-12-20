"""Moving-cut regression, audit faults and independent replay of a saved burst."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from busy_flow import ORIGINAL, TRANSFER, UPSTREAM, BusyTeam, Run, TickClock
from busy_playback import Playback
from busy_study import Study
from busy_telemetry import safe_fields
from choice_flow import STEPS
from sim_identity import json_bytes
from turn_export import records
from weave_flow import Trial


class BusyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Study()

    def test_real_comparisons_for_all_requests_and_both_splits(self):
        s = self.s
        base = s.runs["one"]
        self.assertEqual(base.trial.requests[:3], Trial().requests)
        self.assertEqual(len({r["id"] for r in base.trial.requests}), 30)
        self.assertEqual(sum(r["lane"] == 3 for r in base.trial.requests), 19)
        self.assertEqual(s.result["claims"], 776)
        self.assertEqual(s.result["ids"], 30)
        self.assertTrue(s.result["passed"])
        self.assertEqual(len(base.team.threads), 1)
        for k in ("fixed", "shifted"):
            run = s.runs[k]
            comparison = s.result["comparisons"][k]
            self.assertTrue(comparison["passed"])
            self.assertEqual(comparison["matched"], 764)
            self.assertEqual(comparison["matched_queries"], 10505)
            self.assertEqual(len(set(run.team.threads.values())), 2)
            self.assertEqual(run.trial.outcomes, base.trial.outcomes)
            self.assertEqual(run.exits, base.exits)
            self.assertEqual(run.team.departed, set(range(30)))
            self.assertEqual(sorted(slot for _, slot in run.transfers), list(range(30)))
            for before, after in zip(base.team.frames, run.team.frames, strict=True):
                self.assertEqual(before.keys(), after.keys())
                for slot, r in before.items():
                    self.assertEqual(
                        (r.identity, r.x, r.lanes),
                        (after[slot].identity, after[slot].x, after[slot].lanes),
                    )

    def test_coordinator_moves_the_cut_not_the_cars(self):
        s = self.s
        self.assertEqual(TRANSFER, 239)
        self.assertEqual(s.fixed.frames[:TRANSFER], s.shifted.frames[:TRANSFER])
        self.assertEqual(s.payload(TRANSFER - 1)["boundary"], 420)
        at = s.payload(TRANSFER)
        self.assertEqual(at["boundary"], 180)
        self.assertEqual((at["fixed_a"], at["fixed_b"]), (19, 0))
        self.assertEqual((at["load_a"], at["load_b"]), (10, 9))
        self.assertEqual(at["crossings"], 9)
        self.assertEqual(at["queued"], 11)
        for slot, lanes in [(0, (1, 2)), (3, (3, 2))]:
            history = [s.shifted.frames[i][slot] for i in (238, 239, 240)]
            self.assertEqual(
                [(r.executor, r.owner) for r in history], [(0, 0), (0, 1), (1, 1)]
            )
            for r in history:
                self.assertTrue(UPSTREAM < r.x < ORIGINAL)
                self.assertEqual(r.lanes, lanes)
                self.assertEqual(r.identity, s.fixed.frames[239][slot].identity)
        self.assertEqual(s.payload(273)["held"], 4)
        self.assertEqual(s.payload(394)["owner"], -1)
        self.assertEqual(s.payload(s.end)["completed"], 30)

    def test_front_exactly_on_cut_and_bad_policy(self):
        with self.assertRaises(ValueError):
            BusyTeam("other")
        team = BusyTeam("shifted")
        self.assertEqual(team.region(ORIGINAL), 1)
        self.assertEqual(team.region(UPSTREAM), 0)
        team.frames.extend({} for _ in range(TRANSFER))
        self.assertEqual(team.region(UPSTREAM), 1)
        self.assertEqual(team.region(UPSTREAM - 0.001), 0)

    def test_audit_rejects_wrong_owner_executor_lane_and_identity(self):
        run = self.s.run
        frame = run.team.frames[TRANSFER]
        row = frame[0]
        for change in (
            {"owner": 0},
            {"executor": 1},
            {"identity": frame[1].identity},
            {"lanes": (2,)},
        ):
            with (
                self.subTest(change=change),
                patch.dict(frame, {0: replace(row, **change)}),
                self.assertRaises(ValueError),
            ):
                run.audit()
        self.assertEqual(run.audit(), run.transfers)

    def test_long_tail_is_not_a_full_tick(self):
        clock = TickClock()
        # The second tick costs 24 microseconds. Force a much slower tail.
        times = [1000 * i for i in range(STEPS + 1)]
        times.extend(times[STEPS] + 2000 * i for i in range(1, STEPS + 1))
        times.append(times[-1] + 100_000)
        with patch("busy_flow.perf_counter_ns", side_effect=times):
            for i in range(len(times)):
                clock.mark(i)
        self.assertEqual(
            clock.report(),
            {
                "worst_us": 24,
                "tick": 1,
                "steps": 12,
                "count": 2,
                "tail_steps": 1,
                "tail_us": 100,
            },
        )
        for policy, metrics in self.s.metrics.items():
            raw = self.s.runs[policy].clock.ticks
            self.assertEqual((metrics["count"], metrics["tail_steps"]), (63, 8))
            self.assertEqual(metrics["worst_us"], (max(raw[:-1]) + 999) // 1000)
            self.assertEqual(metrics["tick"], raw.index(max(raw[:-1])))

    def test_timing_and_ownership_do_not_enter_turns(self):
        one = self.s.runs["one"]
        measured = list(self.s.run.turns())
        self.assertEqual(measured, list(one.turns()))
        self.assertEqual(measured, list(Run("shifted", benchmark=False).turns()))
        for key in (
            b'"boundary"',
            b'"executor"',
            b'"owner"',
            b'"worst_us"',
            b'"worker"',
        ):
            self.assertNotIn(key, b"".join(measured))
        other = Study(7, benchmark=False)
        self.assertTrue(other.result["passed"])
        self.assertNotEqual(self.s.focus_id, other.focus_id)
        self.assertFalse(other.metrics)

    def test_window_and_fault_copy(self):
        with tempfile.TemporaryDirectory() as td:
            study = Study(directory=td, benchmark=False)
            p = Playback(study, td)
            assert p.trace.turn_path is not None
            path = p.trace.turn_path
            expected = b"".join(study.runs["one"].turns())
            self.assertEqual(path.read_bytes(), expected)
            p.speed = 4
            for phase, step in study.holds.items():
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, step)
                self.assertEqual(p.payload()["busy"]["phase"], phase)
            p.close()
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), expected
            )
            self.assertTrue(study.verify(path)["passed"])
            fault = study.fault_copy()
            self.assertFalse(fault["passed"])
            self.assertEqual(fault["first"]["tick"], TRANSFER)
            self.assertIn("lanes", fault["first"]["field"])
            self.assertEqual(path.read_bytes(), expected)
            self.assertTrue(Path(fault["first"]["evidence"]).exists())
            bad = Path(td) / "truncated.jsonl"
            bad.write_bytes(b"".join(expected.splitlines(keepends=True)[:-1]))
            self.assertFalse(study.verify(bad)["passed"])

    def test_every_checkpoint_survives_telemetry(self):
        for i in range(self.s.end + 1):
            row = self.s.payload(i)
            self.assertEqual(safe_fields(row), row)
            self.assertEqual(row["held"], row["fixed_held"])


if __name__ == "__main__":
    unittest.main()
