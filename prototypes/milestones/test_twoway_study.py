"""Ten inventoried through lanes, crossed reservations and exact bridge replay."""

import json
import shutil
import unittest
from collections import Counter, defaultdict
from itertools import pairwise
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

import shore_inventory
from choice_flow import GAP
from sim_identity import json_bytes, parse_id
from turn_export import records
from twoway_flow import DIRECTIONS, LENGTH, WEST_GATE
from twoway_playback import Playback
from twoway_study import Run, Study, stops, truck


class BridgeTests(unittest.TestCase):
    def test_ports_match_inventory_and_are_used_on_the_deck(self):
        source = shore_inventory.inventory()
        run = Run()
        layout = run.setup()["layout"]
        lanes = layout["lanes"]
        self.assertEqual(len({v["id"] for v in lanes}), 30)
        deck = {v["deck_id"]: v for v in lanes if v["key"] == "deck"}
        self.assertEqual(len(deck), 10)
        self.assertEqual(set(deck), {r.id for r in source.lanes if r.role == "deck"})
        seen = {
            v["lane_id"]
            for f in run.traffic.frames
            for v in f["vehicles"]
            if v["segment"] == "deck"
        }
        self.assertEqual(seen, {v["id"] for v in deck.values()})
        attachments = layout["attachments"]
        self.assertEqual(len(attachments), 8)
        self.assertEqual(
            {a["id"] for a in attachments},
            {m.id for m in source.movements if m.status != "absent"},
        )
        for a in attachments:
            lane = deck[a["deck_id"]]
            self.assertEqual(lane["id"], a["lane_id"])
            self.assertEqual(lane["direction"], a["direction"])
            self.assertEqual(lane["lane"], a["lane"])
            self.assertEqual(a["evidence"]["status"], "estimated")
            self.assertEqual(a["station"], 380 if a["shore"] == "sf" else 1280)
            self.assertEqual(
                a["station"], lane["start" if a["role"] == "entry" else "end"]
            )
            self.assertEqual(a["lane"], 3 if a["shore"] == "sf" else a["ramp"] + 1)
        self.assertEqual(
            {(lane["start"], lane["end"]) for lane in deck.values()},
            {(380, 1280), (1280, 380)},
        )

    def test_no_cross_direction_effect_from_gate(self):
        a, b = Run(), Run(release=0, workers=2)
        self.assertEqual(
            a.traffic.trials["east"].frames, b.traffic.trials["east"].frames
        )
        self.assertEqual(
            a.traffic.trials["east"].outcomes, b.traffic.trials["east"].outcomes
        )
        self.assertEqual(a.trips[101]["exit_step"], 967)
        self.assertEqual(b.trips[101]["exit_step"], 856)
        self.assertEqual(a.trips[1]["exit_step"], 856)
        self.assertEqual(
            stops(a),
            {
                "deck": 129,
                "claim": 402,
                "crossing": 425,
                "receiving": 631,
                "queue": 740,
                "release": 800,
                "final": 977,
            },
        )
        queue = a.sample(740)["counts"]
        self.assertEqual((queue["west"]["queued"], queue["east"]["queued"]), (12, 0))
        self.assertEqual(queue["east"]["completed"], 8)
        self.assertFalse(a.sample(799)["west_open"])
        self.assertTrue(a.sample(800)["west_open"])
        self.assertEqual(a.sample(800)["counts"]["west"]["queued"], 0)
        self.assertEqual(
            a.trips[101]["entered"], {"approach": 0, "deck": 129, "receiving": 631}
        )

    def test_reservations_continuity_and_ledger(self):
        run = Run()
        requests = {r["slot"]: r for r in run.setup()["demand"]}
        self.assertEqual(len({r["id"] for r in requests.values()}), 24)
        self.assertEqual(len(run.trips), 24)
        lane_meta = {lane["id"]: lane for lane in run.setup()["layout"]["lanes"]}
        previous = {}
        complete = Counter()
        for frame in run.traffic.frames:
            step = frame["step"]
            lanes = defaultdict(list)
            for v in frame["vehicles"]:
                r = requests[v["slot"]]
                self.assertEqual((r["id"], r["direction"]), (v["id"], v["direction"]))
                self.assertEqual(
                    r["arrival"], 12 * r["created_tick"] + r["created_substep"]
                )
                self.assertGreaterEqual(step, r["arrival"])
                east = v["direction"] == "east"
                self.assertAlmostEqual(
                    v["station"], v["x"] if east else LENGTH - v["x"]
                )
                if not east and not frame["west_open"]:
                    self.assertLessEqual(v["x"], WEST_GATE)
                if v["slot"] in previous:
                    prior = previous[v["slot"]]
                    delta = v["x"] - prior["x"]
                    self.assertGreaterEqual(delta, 0)
                    self.assertLessEqual(
                        hypot(delta, v["y"] - prior["y"]), v["speed"] + 3e-7
                    )
                else:
                    self.assertLess(v["x"], 1)
                for key in v["lane_ids"]:
                    self.assertEqual(lane_meta[key]["direction"], v["direction"])
                    self.assertIn(lane_meta[key]["lane"], v["lanes"])
                    self.assertIn(lane_meta[key]["key"], v["segments"])
                    lanes[key].append(v)
                self.assertEqual(
                    len(v["lane_ids"]), len(v["segments"]) * len(v["lanes"])
                )
            for bodies in lanes.values():
                for b, a in pairwise(sorted(bodies, key=lambda v: v["x"])):
                    self.assertGreaterEqual(a["x"] - a["length"] - b["x"], GAP - 1e-6)
            for event in frame["events"]:
                if event["event"] == "complete":
                    slot = event["slot"]
                    complete[slot] += 1
                    v = previous[slot]
                    self.assertEqual(v["direction"], event["direction"])
                    self.assertLess(v["x"] - v["length"], LENGTH)
                    self.assertGreaterEqual(v["x"] + 3.5 - v["length"], LENGTH)
                    self.assertEqual(
                        run.trips[slot]["travel"], step - requests[slot]["arrival"] + 1
                    )
            previous = {v["slot"]: v for v in frame["vehicles"]}
            for d in DIRECTIONS:
                c = frame["counts"][d]
                self.assertEqual(c["requested"], c["completed"] + c["unfinished"])
                self.assertEqual(
                    c["unfinished"],
                    sum(v["direction"] == d for v in previous.values()) + c["offmap"],
                )
                self.assertLessEqual(c["queued"], c["unfinished"])
        self.assertEqual(complete, Counter(dict.fromkeys(requests, 1)))
        self.assertFalse(previous)
        for r in requests.values():
            parse_id(r["id"], "vehicle")
        for query in run.queries:
            if query.leader is not None:
                self.assertEqual(
                    requests[query.slot]["direction"],
                    requests[query.leader]["direction"],
                )

    def test_crossing_keeps_two_separate_dual_claims(self):
        run = Run()
        for d in DIRECTIONS:
            for step, lanes in (
                (401, [4]),
                (402, [4, 3]),
                (425, [4, 3]),
                (457, [4, 3]),
                (458, [3]),
            ):
                v = truck(run.sample(step), d)
                assert v is not None
                self.assertEqual(v["lanes"], lanes)
        crossing = run.sample(425)
        e, w = truck(crossing, "east"), truck(crossing, "west")
        assert e is not None and w is not None
        self.assertEqual(e["x"], w["x"])
        self.assertEqual(e["y"], w["y"])
        self.assertLess(abs(e["station"] - w["station"]), e["length"])
        self.assertTrue(set(e["lane_ids"]).isdisjoint(w["lane_ids"]))

    def test_stable_bytes_across_worker_orders_and_seeds(self):
        a, b = Run(27), Run(27, workers=2)
        self.assertEqual(a.queries, b.queries)
        self.assertEqual(list(a.turns()), list(b.turns()))
        self.assertNotEqual(a.trips[1]["id"], Run(42).trips[1]["id"])
        for invalid in (0, 3, True):
            with self.assertRaises(ValueError):
                Run(workers=invalid)
        for invalid in (-1, a.end + 1, True):
            with self.assertRaises(ValueError):
                a.sample(invalid)

    @unittest.skipUnless(shutil.which("rustc"), "requires Rust")
    def test_recorded_assignments_and_replay_failure(self):
        with TemporaryDirectory() as directory:
            study = Study(directory=directory)
            self.assertTrue(study.result["passed"])
            self.assertEqual(study.result["matched_queries"], 15639)
            self.assertEqual(study.result["matched"], 978)
            p = Playback(study, directory)
            assert p.trace.turn_path is not None
            path = p.trace.turn_path
            original = path.read_bytes()
            p.speed = 4
            for name, hold in study.holds.items():
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, hold)
                for direction in DIRECTIONS:
                    p.follow(direction)
                    data = p.payload()["twoway"]
                    self.assertEqual(data["phase"], name)
                    self.assertEqual(data["direction"], direction)
                    self.assertEqual(data["id"], study.view.trips[data["slot"]]["id"])
                    if name == "crossing":
                        self.assertEqual(data["held"], 24)
            p.close()
            self.assertEqual(path.read_bytes(), original)
            self.assertTrue(study.verify(path)["passed"])
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), original
            )
            rows = original.splitlines(keepends=True)
            row = json.loads(rows[425])
            body = truck(row["state"]["sample"], "west")
            assert body is not None
            body["direction"] = "east"
            rows[425] = json_bytes(row) + b"\n"
            copy = Path(directory) / "swapped.jsonl"
            copy.write_bytes(b"".join(rows[:-1]))
            check = study.verify(copy)
            self.assertFalse(check["passed"])
            self.assertEqual(check["first"]["tick"], 425)
            self.assertTrue(check["first"]["field"].endswith(".direction"))
            rows[425] = b"invalid\n"
            copy.write_bytes(b"".join(rows))
            broken = study.verify(copy)
            self.assertFalse(broken["passed"])
            self.assertEqual(broken["first"]["record"], 426)
            self.assertNotIn("tick", broken["first"])
