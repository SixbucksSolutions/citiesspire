"""Integrated regression checks for paired traffic and worker boundaries."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from crossing_flow import STEPS
from demand_study import generate, sites
from playtest_events import PlaytestReader
from roadworks_bridge import ACCESS_LIMIT, CLOSE, REOPEN
from roadworks_exit import Landing
from roadworks_playback import Playback
from roadworks_study import CASES, Study, Trial, compare, demand
from roadworks_view import receiving_vehicles
from roadworks_workers import Team
from sim_identity import json_bytes


class RoadworksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Study()

    def test_same_demand_and_conditions(self):
        expected = generate(42, sites(42, "base"))
        for arm in self.s.arms.values():
            self.assertEqual(len(arm.requests), 72)
            for actual, reference in zip(arm.requests, expected, strict=True):
                self.assertEqual({k: actual[k] for k in reference}, reference)
                self.assertEqual(
                    (actual["created_tick"], actual["created_substep"]),
                    divmod(round(reference["arrival"] * STEPS), STEPS),
                )
        a, b = (arm.setup["layout"] for arm in self.s.arms.values())
        self.assertEqual({**a, "closure": b["closure"]}, b)
        for t in range(CLOSE):
            x, y = self.s.base.at(t), self.s.works.at(t)
            self.assertEqual({**x, "works": True}, y)
        self.assertEqual(self.s.base.stats["at_90"], 21)
        self.assertEqual(self.s.works.stats["at_90"], 20)

    def test_handoff_slots_and_wait_conservation(self):
        for arm in self.s.arms.values():
            previous = set()
            received = set()
            departed = set()
            waited = 0
            for frame in arm.frames:
                t = frame["tick"]
                arrivals = [
                    e["id"] for e in frame["events"] if e["event"] == "received"
                ]
                self.assertEqual(set(arrivals), previous)
                self.assertFalse(received.intersection(arrivals))
                received.update(arrivals)
                previous = set(frame["transfers"])
                occupants = {v["id"] for v in frame["vehicles"]}
                self.assertEqual(
                    previous,
                    {v["id"] for v in frame["vehicles"] if v["stage"] == "transfer"},
                )
                self.assertEqual(len(occupants), len(frame["vehicles"]))
                for d in frame["departures"]:
                    self.assertNotIn(d["id"], departed)
                    self.assertIn(d["id"], received)
                    self.assertEqual(arm.routes[d["id"]], d["route"])
                    waited += d["wait_steps"]
                    departed.add(d["id"])
                self.assertEqual(
                    occupants | departed,
                    {v["id"] for v in arm.requests if v["arrival"] <= t},
                )
                self.assertFalse(occupants & departed)
                self.assertAlmostEqual(
                    frame["counts"]["waiting"],
                    (waited + sum(v["wait_steps"] for v in frame["vehicles"])) / STEPS,
                )
                for direction in ("in", "out"):
                    self.assertLessEqual(frame["access_used"][direction], ACCESS_LIMIT)
                    self.assertEqual(
                        frame["free"][direction]
                        + len(receiving_vehicles(frame["vehicles"], direction)),
                        arm.capacity,
                    )
                    transfers = sum(
                        arm.by_id[i]["direction"] == direction for i in previous
                    )
                    self.assertLessEqual(transfers, frame["credits"][direction])
                    if t:
                        self.assertEqual(
                            frame["credits"][direction],
                            arm.at(t - 1)["free"][direction],
                        )
            self.assertEqual(departed, received)
            self.assertFalse(previous)
            self.assertEqual(
                Counter(arm.by_id[i]["direction"] for i in received),
                {"in": 36, "out": 36},
            )
            self.assertAlmostEqual(
                arm.stats["mean"],
                sum(d["exit_step"] / STEPS - d["arrival"] for d in arm.done.values())
                / 72,
            )
            self.assertEqual(arm.stats["unserved"], 0)

    def test_pressure_propagates_to_signal_and_clears(self):
        tight = self.s.works
        with Team(1) as team:
            roomy = Trial(team, 42, "works", self.s.requests, capacity=72)
        self.assertEqual(roomy.stats["blocked_ticks"], 0)
        self.assertEqual(roomy.stats["full_entry"], 0)
        self.assertGreater(tight.stats["blocked_ticks"], 0)
        self.assertGreater(tight.stats["full_entry"], 0)
        self.assertGreater(tight.stats["held_green"], roomy.stats["held_green"])
        self.assertTrue(
            any(f["held_at_green"] and f["counts"]["blocked"] for f in tight.frames)
        )
        self.assertGreater(tight.stats["waiting"], roomy.stats["waiting"])
        self.assertEqual(tight.frames[-1]["free"], {"in": 5, "out": 5})
        self.assertEqual(tight.frames[-1]["access_used"], {"in": 0, "out": 0})

    def test_closure_reroutes_and_reopens_without_wrong_direction_changes(self):
        arm = self.s.works
        self.assertEqual(len(arm.rerouted), 2)
        self.assertEqual(len(self.s.switched), 12)
        for i, req in arm.by_id.items():
            if req["direction"] == "in":
                self.assertEqual(arm.travel[i], self.s.base.travel[i])
        events = [e for f in arm.frames for e in f["events"]]
        affected = [
            e
            for e in events
            if e["event"] == "deck entered"
            and (e["direction"], e["route"], e["lane"]) == ("out", "bay", 2)
        ]
        self.assertTrue(any(e["step"] < CLOSE * STEPS for e in affected))
        self.assertTrue(any(e["step"] >= REOPEN * STEPS for e in affected))
        self.assertFalse(
            any(CLOSE * STEPS <= e["step"] < REOPEN * STEPS for e in affected)
        )
        for e in events:
            if e["event"] == "rerouted":
                self.assertEqual(e["from_route"], "bay")
                self.assertEqual(e["route"], "gate")
                self.assertEqual(e["step"], CLOSE * STEPS)
        self.assertTrue(arm.at(CLOSE)["closed"])
        self.assertFalse(arm.at(REOPEN)["closed"])

    def test_unreachable_requests_are_explicit(self):
        requests = demand(42)[:6]
        requests[0]["access_ticks"] = {}
        study = Study(requests=requests)
        for arm in study.arms.values():
            self.assertEqual(arm.stats["unserved"], 1)
            self.assertEqual(arm.stats["completed"], 5)
            self.assertNotIn(requests[0]["id"], arm.routes)
            self.assertEqual(arm.stats["unfinished"], 0)

    def test_both_worker_counts_match_every_record(self):
        proof = compare(self.s)
        self.assertTrue(proof["identical"])
        self.assertEqual(proof["matched"], sum(m.end + 1 for m in self.s.arms.values()))
        self.assertEqual(proof["matched"], proof["total"])
        for r in proof["runs"].values():
            self.assertEqual(r["handoffs"], 72)
            self.assertTrue(r["one_ms"] > 0 and r["two_ms"] > 0)

    def test_changed_event_is_detected_and_retained(self):
        original = Trial.turns

        def changed(arm):
            for tick, line in enumerate(original(arm)):
                if tick == CLOSE and arm is not self.s.base:
                    row = json.loads(line)
                    row["state"]["sample"]["events"].append({"event": "extra"})
                    line = json_bytes(row) + b"\n"
                yield line

        with tempfile.TemporaryDirectory() as td, patch.object(Trial, "turns", changed):
            report = compare(self.s, evidence=td)
            self.assertFalse(report["identical"])
            diff = report["first_difference"]
            self.assertEqual((diff["tick"], diff["case"]), (CLOSE, "open"))
            folder = Path(diff["evidence"])
            self.assertTrue(
                (folder / "reference.jsonl").read_bytes()
                != (folder / "candidate.jsonl").read_bytes()
            )

    def test_landing_rejects_repeated_transfer(self):
        arm = self.s.works
        f = next(frame for frame in arm.frames if frame["transfers"])
        row = next(v for v in f["vehicles"] if v["stage"] == "transfer")
        landing = Landing(42, 5)
        for k in range(1, f["tick"] + 1):
            landing.advance(k, [])
        with self.assertRaises(ValueError):
            landing.advance(f["tick"] + 1, [row, row])
        landing.advance(f["tick"] + 1, [row])
        with self.assertRaises(ValueError):
            landing.advance(f["tick"] + 2, [row])

    def test_trace_and_playback_follow_the_same_turns(self):
        with tempfile.TemporaryDirectory() as td:
            p = Playback(self.s, td)
            assert p.session is not None
            reader = PlaytestReader(Path(td), p.session)
            try:
                for case in reversed(CASES):
                    p.select(case)
                    p.seek(0)
                    p.toggle()
                    p.seek(p.arm.end, guided=True)
                    self.assertEqual(p.tick, CLOSE)
                    note = reader.poll()[-1]
                    self.assertIn("works_case=" + case, note)
                    p.follow(1)
                    p.find()
                    self.assertIn(p.identity, p.current["transfers"])
                    p.seek(5)
                    p.toggle()
                    sample = json_bytes(p.current)
                    p.display(0.75)
                    self.assertEqual(sample, json_bytes(p.current))
                    p.seek(p.arm.end)
                    self.assertTrue(p.complete)
                    self.assertIsNone(p.trace.turn_error)
                    assert p.trace.turn_path is not None
                    with p.trace.turn_path.open("rb") as stream:
                        for a, b in zip(stream, p.arm.turns(), strict=True):
                            self.assertTrue(a == b)
                    reports = [note for _ in range(8) for note in reader.poll()]
                    self.assertIn("current_completed=72", reports[-1])
                    self.assertIn("current_at_90=", reports[-1])
                p.record_check(
                    {"workers": 2, "matched": 7, "total": 7, "identical": True}
                )
                self.assertIn("works_matched=7", reader.poll()[-1])
            finally:
                p.finish("window_close")
