"""The routing slice uses the actual lane, ownership and exit machinery."""

import json
import shutil
import unittest
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from choice_flow import GAP, PythonLookup
from diversion_flow import (
    ALTERNATE,
    DIRECT,
    FOCUS,
    LENGTH,
    MODES,
    OPEN_STEP,
    STOP_X,
    Routing,
)
from diversion_playback import Playback
from diversion_study import Run, Study, stops
from fixture_format import FIXTURES
from fixture_lab import load
from handoff_workers import Team
from sim_identity import json_bytes
from turn_export import records


class DiversionTests(unittest.TestCase):
    def test_preserve_identity_history_and_motion(self):
        a, b, c = (Run(PythonLookup(), mode=m) for m in MODES)
        source = load(FIXTURES / "diversion.json", "diversion")["body"]["creation"][
            "requests"
        ]
        for r in b.setup()["demand"]:
            original = next(d for d in source if d["slot"] == r["slot"])
            self.assertEqual(original, {k: r[k] for k in original})
        self.assertEqual(
            stops(b),
            {
                "approach": 153,
                "closure": 156,
                "fork": 168,
                "surface": 213,
                "waiting": 328,
                "release": 520,
                "final": 572,
            },
        )
        for run in (b, c):
            self.assertEqual(run.setup()["demand"], a.setup()["demand"])
            self.assertEqual(run.setup()["layout"], a.setup()["layout"])
            self.assertEqual(run.trial.frames[:156], a.trial.frames[:156])
            for step in range(156, 168):
                self.assertEqual(
                    run.sample(step)["vehicles"], a.sample(step)["vehicles"]
                )
                self.assertFalse(run.sample(step)["informed"])
            self.assertTrue(run.sample(168)["informed"])
            self.assertEqual(run.sample(168)["history"], list(DIRECT[:2]))
        self.assertEqual(a.sample(a.end)["history"], [*DIRECT, "receiver"])
        self.assertEqual(b.sample(b.end)["history"], [*ALTERNATE, "receiver"])
        self.assertEqual(b.sample(168)["vehicles"][1]["lanes"], [1, 2])
        self.assertEqual(b.sample(213)["vehicles"][1]["lanes"], [2])
        self.assertEqual(b.sample(248)["vehicles"][1]["lanes"], [2, 1])
        self.assertEqual(b.sample(304)["vehicles"][1]["lanes"], [1])
        self.assertTrue(b.routing.graph.legal(b.routing.history[FOCUS], b.routing.bans))
        self.assertFalse(
            b.routing.graph.legal(a.routing.history[FOCUS], b.routing.bans)
        )
        self.assertEqual(
            b.routing.graph.route("junction", "receiver", b.routing.bans),
            DIRECT[1:] + ("receiver",),
        )

    def test_no_route_separate_from_temporary_wait(self):
        run = Run(PythonLookup(), mode="isolated")
        self.assertEqual(run.end, 562)
        event = run.sample(168)["events"][-1]
        self.assertEqual(event["event"], "no_route")
        self.assertEqual(event["at"], run.sample(167)["vehicles"][1])
        f = run.sample(stops(run)["waiting"])
        self.assertEqual(f["counts"]["unserved"], 1)
        self.assertEqual(f["counts"]["completed"], 0)
        self.assertEqual(f["counts"]["unfinished"], 1)
        self.assertEqual(f["counts"]["queued"], 1)
        self.assertEqual([v["slot"] for v in f["vehicles"]], [38])
        lead, car = run.sample(run.end)["outcomes"]
        self.assertEqual(lead["status"], "completed")
        self.assertEqual(lead["history"], [*DIRECT, "receiver"])
        self.assertEqual(car["history"], list(DIRECT[:2]))
        self.assertIsNone(car["travel"])
        self.assertEqual(car["status"], "unserved")
        self.assertEqual(car["resolved_step"], 168)

    def test_clearance_and_conservation_for_different_vehicle_sizes(self):
        for seed in (42, 1, 3, 9):
            for mode in MODES:
                run = Run(PythonLookup(), seed, mode)
                last = {}
                for f in run.trial.frames:
                    c = f["counts"]
                    self.assertEqual(
                        c["requested"], c["completed"] + c["unfinished"] + c["unserved"]
                    )
                    self.assertEqual(c["unfinished"], c["offmap"] + len(f["vehicles"]))
                    for lane in (1, 2):
                        occupants = sorted(
                            (v for v in f["vehicles"] if lane in v["lanes"]),
                            key=lambda v: v["x"],
                        )
                        for follower, leader in pairwise(occupants):
                            self.assertGreaterEqual(
                                leader["x"] - leader["length"] - follower["x"],
                                GAP - 1e-6,
                            )
                    for v in f["vehicles"]:
                        prev = last.get(v["id"], 0.0)
                        self.assertGreaterEqual(v["x"], prev)
                        self.assertLessEqual(v["x"] - prev, v["speed"] + 1e-6)
                        last[v["id"]] = v["x"]
                        if f["step"] < OPEN_STEP:
                            self.assertLessEqual(v["x"], STOP_X)
                    for event in f["events"]:
                        if event["event"] == "complete":
                            v = next(
                                v
                                for v in run.sample(f["step"] - 1)["vehicles"]
                                if v["slot"] == event["slot"]
                            )
                            self.assertLess(v["x"] - v["length"], LENGTH)
                            self.assertGreaterEqual(v["x"] + 3.5 - v["length"], LENGTH)
                            self.assertTrue(f["gate_open"])
                self.assertEqual(run.sample(run.end)["counts"]["unfinished"], 0)

    def test_report_clock_and_input_guards(self):
        early, late = (
            Run(PythonLookup(), mode="detour", late=t) for t in (False, True)
        )
        self.assertEqual(early.trial.frames[:120], late.trial.frames[:120])
        self.assertTrue(early.sample(120)["informed"])
        self.assertEqual(early.sample(156)["route"], "surface")
        self.assertEqual(late.sample(156)["route"], "freeway")
        for mode in ("invalid", None):
            with self.assertRaises(ValueError):
                Routing(42, mode)
        for step in (-1, True, early.end + 1):
            with self.assertRaises(ValueError):
                early.sample(step)

    @unittest.skipUnless(shutil.which("rustc"), "requires Rust")
    def test_workers_window_bytes_and_first_mismatch(self):
        with TemporaryDirectory() as root:
            for mode in MODES:
                study = Study(mode=mode, directory=root)
                self.assertTrue(study.result["passed"])
                self.assertEqual(
                    study.result["matched_queries"], study.result["queries"]
                )
                with Team(2) as team:
                    other = Run(PythonLookup(), mode=mode, dispatcher=team)
                    self.assertEqual(len(team.threads), 2)
                self.assertEqual(list(other.turns()), list(study.turns()))
                p = Playback(study, root)
                p.speed = 4
                for stop in study.holds.values():
                    p.play()
                    while p.running:
                        p.advance()
                    self.assertEqual(p.step, stop)
                p.close()
                path = p.trace.turn_path
                assert path is not None
                self.assertTrue(study.verify(path)["passed"])
                self.assertEqual(
                    [json_bytes(row) + b"\n" for row in records(p.trace.path)],
                    list(study.turns()),
                )
                data = path.read_bytes().splitlines(keepends=True)
                fork = study.holds["fork"]
                row = json.loads(data[fork])
                row["state"]["sample"]["route"] = "broken"
                data[fork] = json_bytes(row) + b"\n"
                copy = Path(root) / "bad.jsonl"
                copy.write_bytes(b"".join(data[:-1]))
                check = study.verify(copy)
                self.assertFalse(check["passed"])
                self.assertEqual(check["first"]["tick"], fork)
                self.assertIn("route", check["first"]["field"])
