"""Local process transport, state isolation, and landing reservation regressions."""

import importlib.util
import multiprocessing as mp
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from roadworks_workers import Team

BRIDGE = """
import time

class Bridge:
    def __init__(self, seed, requests, works):
        self.requests = requests
        self.works = works
        self.result = {}

    def advance(self, tick, credits):
        mode = self.requests.get("mode")
        if mode == "fail":
            raise ValueError("deliberate partition failure")
        if mode == "slow":
            time.sleep(5)
        transfers = []
        count = credits["out"] + 1 if mode == "overcredit" else int(tick % 2 != 0)
        for index in range(count):
            transfers.append({"id": f"trip-{tick}-{index}", "direction": "out",
                              "transfer_step": tick * 12})
        if mode == "badstep" and transfers:
            transfers[0]["transfer_step"] = (tick - 1) * 12
        if mode == "badidentity" and transfers:
            transfers[0].pop("id")
        credits.clear()
        self.result.clear()
        self.result.update(transfers=transfers, marker=self.requests.get("marker"))
        return self.result
"""

LANDING = """
class Landing:
    def __init__(self, seed, capacity):
        self.capacity = capacity

    def advance(self, tick, previous):
        occupied = {"out": 0, "in": 0}
        for trip in previous:
            occupied[trip["direction"]] += 1
            trip["mutated"] = True
        previous.clear()
        return {"free": {direction: self.capacity - count
                         for direction, count in occupied.items()}}
"""


class TeamTests(unittest.TestCase):
    def setUp(self):
        # Spawn inherits sys.path; temporary modules exercise genuine child
        # processes independently of the concurrent simulation implementation.
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        modules = {}
        for name, source in (("roadworks_bridge", BRIDGE), ("roadworks_exit", LANDING)):
            path = root / f"{name}.py"
            path.write_text(source, encoding="utf-8")
            spec = importlib.util.spec_from_file_location(name, path)
            assert spec is not None and spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            modules[name] = module
        module_patch = patch.dict(sys.modules, modules)
        module_patch.start()
        self.addCleanup(module_patch.stop)
        path_patch = patch.object(sys, "path", [str(root), *sys.path])
        path_patch.start()
        self.addCleanup(path_patch.stop)

    def test_direct_and_spawned_match_and_reuse_processes(self):
        records = []
        for workers in (1, 2):
            with self.subTest(workers=workers), Team(workers) as team:
                expected_pids = set(team.pids)
                self.assertEqual(len(expected_pids), workers)
                if workers == 2:
                    self.assertNotIn(os.getpid(), expected_pids)
                else:
                    self.assertEqual(expected_pids, {os.getpid()})
                runs = []
                for _ in range(2):
                    team.reset(12, {}, {}, 2)
                    runs.append([team.advance(tick) for tick in range(1, 5)])
                    self.assertEqual(team.pids, expected_pids)
                self.assertEqual(runs[0], runs[1])
                records.append(runs[0])
            self.assertFalse(expected_pids & {p.pid for p in mp.active_children()})
        self.assertEqual(records[0], records[1])
        first, second, third, _ = records[0]
        self.assertEqual(first[2], {"out": 2, "in": 2})
        self.assertEqual(first[3], {"out": 1, "in": 2})
        self.assertEqual(second[1]["free"], {"out": 1, "in": 2})
        self.assertEqual(second[2], first[3])
        self.assertEqual(third[1]["free"], {"out": 2, "in": 2})
        self.assertNotIn("mutated", first[0]["transfers"][0])

    def test_copies_inputs_outputs_and_reserved_batch(self):
        for workers in (1, 2):
            with self.subTest(workers=workers), Team(workers) as team:
                requests = {"marker": "original"}
                team.reset(1, requests, {}, 2)
                requests["marker"] = "changed"
                first = team.advance(1)
                self.assertEqual(first[0]["marker"], "original")
                first[0]["transfers"][0]["direction"] = "in"
                first[2].clear()
                first[3].clear()
                second = team.advance(2)
                self.assertEqual(second[1]["free"], {"out": 1, "in": 2})
                self.assertEqual(second[2], {"out": 1, "in": 2})

    def test_rejects_invalid_tick_and_requires_new_team_after_failure(self):
        for tick in (0, 2, True, 1.0):
            with self.subTest(tick=tick), Team(1) as team:
                team.reset(1, {}, {}, 2)
                with self.assertRaises(ValueError):
                    team.advance(tick)
                with self.assertRaises(RuntimeError):
                    team.reset(1, {}, {}, 2)
        with Team(1) as team, self.assertRaises(RuntimeError):
            team.advance(1)

    def test_credit_and_transfer_validation_closes_all_children(self):
        for mode in ("overcredit", "badstep", "badidentity"):
            for workers in (1, 2):
                with self.subTest(mode=mode, workers=workers), Team(workers) as team:
                    team.reset(1, {"mode": mode}, {}, 2)
                    pids = set(team.pids)
                    with self.assertRaises(ValueError):
                        team.advance(1)
                    self.assertFalse(pids & {p.pid for p in mp.active_children()})

    def test_child_error_and_timeout_close_children(self):
        for mode, timeout, error in (
            ("fail", 10.0, RuntimeError),
            ("slow", 1.0, TimeoutError),
        ):
            with self.subTest(mode=mode), Team(2, timeout=timeout) as team:
                team.reset(1, {"mode": mode}, {}, 2)
                pids = set(team.pids)
                with self.assertRaises(error):
                    team.advance(1)
                self.assertFalse(pids & {p.pid for p in mp.active_children()})

    def test_stale_response_is_rejected(self):
        with Team(2) as team:
            team.reset(1, {}, {}, 2)
            with (
                patch.object(team, "_receive", return_value=[("ok", 0, 1, {})] * 2),
                self.assertRaisesRegex(RuntimeError, "Stale"),
            ):
                team.advance(1)

    def test_context_lifetime_and_configuration(self):
        for workers in (0, 3, True):
            with self.assertRaises(ValueError):
                Team(workers)
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                Team(1, timeout=timeout)
        team = Team(1)
        with self.assertRaises(RuntimeError):
            team.reset(1, {}, {}, 2)
        with team:
            team.reset(1, {}, {}, 2)
        team.close()
        with self.assertRaises(RuntimeError):
            team.__enter__()


if __name__ == "__main__":
    unittest.main()
