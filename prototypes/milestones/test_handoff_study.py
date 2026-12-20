"""Movement ownership, spatial cut, independent replay and failure retention."""

import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from threading import get_ident

from choice_flow import Body, PythonLookup
from handoff_playback import Playback
from handoff_study import Study, compare_runs, validate
from handoff_workers import BOUNDARY, Team
from loop_flow import demand
from loop_study import Run
from sim_identity import json_bytes


class WorkerTests(unittest.TestCase):
    def test_actual_executors_and_exact_boundary(self):
        car = Body(demand(42)[0], 3, target=2)
        cars = [car]
        visits = []

        def see(body):
            visits.append((get_ident(), body.trip["id"], tuple(body.lanes)))

        def advance(body):
            see(body)
            body.x += BOUNDARY

        with Team(2) as team:
            team.step(0, cars, see, advance)
            self.assertEqual(team.owners, {0: 1})
            team.step(1, cars, see, advance)
        self.assertEqual(
            [t for t, _, _ in visits], [team.threads[0]] * 2 + [team.threads[1]] * 2
        )
        self.assertEqual(len(set(team.threads.values())), 2)
        self.assertNotIn(get_ident(), team.threads.values())
        self.assertEqual(
            {(identity, lanes) for _, identity, lanes in visits},
            {(car.trip["id"], (3, 2))},
        )
        self.assertTrue(team.frames[0][0].transferred)
        self.assertFalse(team.frames[1][0].transferred)

    def test_lost_or_duplicated_ownership_fails_closed(self):
        def noop(_):
            pass

        for n in (True, 0, 3):
            with self.assertRaises(ValueError):
                Team(n)
        for failure in ("owner", "reservation", "identity", "missing", "duplicate"):
            car = Body(demand(42)[0], 3, target=2)
            cars = [car]
            with self.subTest(failure=failure), Team(2) as team:
                team.step(0, cars, noop, noop)
                if failure == "owner":
                    team.owners[0] = 1
                elif failure == "reservation":
                    car.target = None
                elif failure == "identity":
                    car.trip["id"] = demand(42)[1]["id"]
                elif failure == "missing":
                    cars.clear()
                else:
                    cars.append(car)
                with self.assertRaises(ValueError):
                    team.step(1, cars, noop, noop)

    def test_front_first_with_slot_tie_and_fault_propagation(self):
        a, b = demand(42)[:2]
        order = []

        def fail(_):
            raise RuntimeError("movement failed")

        def log(body):
            order.append(body.trip["slot"])

        with Team(2) as team:
            with self.assertRaisesRegex(RuntimeError, "movement failed"):
                team.step(0, [Body(b, 2), Body(a, 3)], log, fail)
            self.assertEqual(order, [0, 1])
            self.assertFalse(team.frames)

    def test_baseline_difference_before_worker_difference(self):
        a, b = Run(PythonLookup()), Run(PythonLookup())
        for run in (a, b):
            run.trial.frames[10]["counts"]["waiting"] += 1
        b.trial.frames[20]["counts"]["waiting"] += 1
        with tempfile.TemporaryDirectory() as folder:
            result = compare_runs(a, b, 42, folder)
            self.assertFalse(result["passed"])
            first = result["first"]
            assert first is not None
            self.assertEqual((first["comparison"], first["step"]), ("baseline", 10))
            self.assertEqual(first["field"], "state.sample.counts.waiting")
            evidence = Path(first["evidence"])
            self.assertEqual(
                (evidence / "candidate.jsonl").read_bytes(), list(a.turns())[10]
            )


@unittest.skipUnless(shutil.which("rustc"), "Rust leader lookup required")
class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.study = Study(directory=cls.folder.name, benchmark=False)

    def test_every_committed_step_and_ledger(self):
        s = self.study
        self.assertTrue(s.result["passed"])
        self.assertEqual(s.one.queries, s.two.queries)
        self.assertEqual(len(s.one.queries), 5147)
        self.assertEqual(s.result["matched"], 455)
        self.assertEqual(s.report()["moves"], 1798)
        self.assertEqual(s.report()["single"], s.report()["split"])
        self.assertEqual(s.one.trial.outcomes, s.two.trial.outcomes)
        self.assertEqual(s.two.exits, {1: 414, 0: 424, 2: 434, 3: 444, 4: 454})
        self.assertEqual(s.transfers, [(62, 1), (241, 0), (257, 2), (271, 3), (286, 4)])
        self.assertEqual(s.holds["queue"], 158)
        self.assertEqual(s.payload(158)["queued"], 5)
        self.assertEqual(s.payload(158)["x"], 94.0)
        for step, pair in ((240, (0, 0)), (241, (0, 1)), (242, (1, 1))):
            r = s.split.frames[step][0]
            self.assertEqual((r.executor, r.owner), pair)
            self.assertEqual(r.lanes, (3, 2))
            self.assertEqual(r.identity, s.single.frames[step][0].identity)
        self.assertEqual(s.split.frames[266][0].lanes, (2,))
        self.assertEqual(s.payload(424)["owner"], -1)
        self.assertEqual(s.payload(424)["executor"], 1)
        self.assertEqual(s.payload(425)["executor"], -1)
        raw = b"".join(s.two.turns())
        self.assertEqual(
            sha256(raw).hexdigest(),
            "38fa6b2cd2522522b41fb564d9f8a91e95306faca1bf1a67a82de7bfb75562ea",
        )
        for key in (
            b"executor",
            b"owner",
            b"worker",
            b"peak_bytes",
            b"elapsed_us",
            b"session_",
        ):
            self.assertNotIn(key, raw)

    def test_wrong_executor_on_first_received_step(self):
        team = self.study.split
        row = team.frames[242]
        original = row[0]
        try:
            row[0] = replace(original, executor=0)
            with self.assertRaisesRegex(ValueError, "continuity failed at 242"):
                validate(self.study.two, team)
        finally:
            row[0] = original

    def test_disk_playback_and_lost_lane(self):
        s = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(s, folder)
            try:
                p.speed = 4
                for phase, stop in s.holds.items():
                    p.play()
                    for _ in range(s.end + 1):
                        if not p.running:
                            break
                        p.advance()
                    self.assertFalse(p.running)
                    self.assertEqual(p.step, stop)
                    self.assertEqual(p.payload()["handoff"]["phase"], phase)
                path = p.trace.turn_path
                assert path is not None
                self.assertEqual(path.read_bytes(), b"".join(s.one.turns()))
                result = s.verify(path)
                self.assertTrue(result["passed"])
                p.verified(result)
                lines = path.read_bytes().splitlines(keepends=True)
                row = json.loads(lines[241])
                row["state"]["sample"]["vehicles"][0]["lanes"] = [2]
                lines[241] = json_bytes(row) + b"\n"
                bad = Path(folder) / "bad.jsonl"
                bad.write_bytes(b"".join(lines))
                fault = s.verify(bad)
                self.assertFalse(fault["passed"])
                first = fault["first"]
                assert first is not None
                self.assertEqual((first["record"], first["tick"]), (242, 241))
                self.assertEqual(
                    first["field"], "state.sample.vehicles[0].lanes.length"
                )
                self.assertEqual(
                    (Path(first["evidence"]) / "candidate.jsonl").read_bytes(),
                    lines[241],
                )
                self.assertEqual(path.read_bytes(), b"".join(s.two.turns()))
            finally:
                p.close()
