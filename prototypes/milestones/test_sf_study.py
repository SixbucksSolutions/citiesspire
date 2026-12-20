"""Directed SF paths, physical crossing and viewer recording regressions."""

import json
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from itertools import pairwise
from math import dist
from pathlib import Path

import shore_inventory
from path_rules import Network
from sf_network import ESSEX, FREMONT, LOWER, Shore, audit, damaged_copy, through
from sf_playback import Playback
from sf_study import Probe, Run, Study
from sim_identity import json_bytes, parse_id
from turn_export import records
from twoway_flow import Corridor


class NetworkTests(unittest.TestCase):
    def test_coverage_and_identifiers_across_accepted_inputs(self):
        shore = Shore()
        source = shore_inventory.inventory()
        corridor = Corridor(42)
        self.assertEqual(set(shore.boundaries), {lane.key for lane in source.lanes})
        self.assertEqual(len(shore.links), 22)
        self.assertEqual(len({r.id for r in shore.links.values()}), 22)
        self.assertEqual(len({r["id"] for r in shore.connections}), 12)
        self.assertEqual([row["index"] for row in shore.connections], list(range(12)))
        self.assertEqual(
            [r["label"] for r in shore.connections[2:]],
            [f"L_{d}{n}" for d in ("E", "W") for n in range(1, 6)],
        )
        for item in source.lanes:
            binding = shore.boundaries[item.key]
            self.assertEqual(binding["source_id"], item.id)
            if item.role == "deck":
                n = int(item.slot[1:])
                self.assertEqual(
                    binding["lane_id"], corridor.lanes[item.direction, "deck", n]["id"]
                )
                leg = "approach" if item.direction == "east" else "receiving"
                self.assertEqual(
                    shore.links[through(item.direction, n)].id,
                    corridor.lanes[item.direction, leg, n]["id"],
                )
            elif item.shore == "sf":
                self.assertEqual(binding["lane_id"], item.id)
            else:
                self.assertNotIn(item.key, shore.graph.links)
                self.assertNotIn("lane_id", binding)
                self.assertTrue(binding["boundary"])
        self.assertEqual(
            {a["id"] for a in corridor.attachments if a["shore"] == "sf"},
            {r["id"] for r in shore.connections[:2]},
        )
        for conn in shore.connections:
            self.assertTrue(conn["estimated"])
            self.assertEqual((conn["created_tick"], conn["created_substep"]), (0, 0))
            parse_id(conn["id"], "movement")

    def test_only_explicit_movements_route(self):
        shore = Shore()
        valid = {(ESSEX, "east.deck.D3"), ("west.deck.D3", FREMONT)}
        for n in range(1, 6):
            valid.add((through("east", n), f"east.deck.D{n}"))
            valid.add((f"west.deck.D{n}", through("west", n)))
        self.assertEqual(set(shore.movements), valid)
        for left in (*shore.links, LOWER):
            for right in (*shore.links, LOWER):
                if left == right:
                    continue
                route = shore.graph.route(left, right)
                self.assertEqual(
                    route, (left, right) if (left, right) in valid else None
                )
        self.assertEqual(set(shore.graph.links), set(shore.links))

    def test_negative_control_classifies_without_contamination(self):
        shore = Shore()
        original = deepcopy(shore.graph.moves)
        broken = damaged_copy(shore.graph)
        result = audit(broken, shore.atlas)
        self.assertEqual(result["missing"], ["Essex → L_E3"])
        self.assertEqual(result["extra"], ["L_E2 → L_E3"])
        self.assertEqual(result["illegal"], ["L_W3 → lower road"])
        self.assertEqual(len(result["uncertain"]), 12)
        self.assertEqual(original, shore.graph.moves)
        self.assertEqual(
            shore.graph.route(ESSEX, "east.deck.D3"), (ESSEX, "east.deck.D3")
        )
        self.assertIsNone(broken.route(ESSEX, "east.deck.D3"))
        shore.graph = broken
        with self.assertRaises(ValueError):
            shore.require_coverage()
        with self.assertRaises(ValueError):
            Probe(shore, 0)
        with self.assertRaises(ValueError):
            shore.route((through("east", 2), "east.deck.D3"))

    def test_duplicate_wrong_direction_and_removed_section(self):
        shore = Shore()
        graph = Network(shore.graph.links, shore.graph.moves)
        graph.moves[ESSEX] += ("east.deck.D3", "west.deck.D3")
        graph.links.pop("east.deck.D1")
        issues = audit(graph, shore.atlas)
        self.assertEqual(issues["extra"], ["Essex → L_E3"])
        self.assertEqual(issues["missing"], ["L_E1 → L_E1"])
        self.assertCountEqual(issues["illegal"], ["Essex → L_W3", "L_E1 → L_E1"])
        self.assertFalse(any(shore.graph.route(key, LOWER) for key in shore.links))


class MotionTests(unittest.TestCase):
    def test_drive_all_connections_independently(self):
        shore = Shore()
        for i, c in enumerate(shore.connections):
            with self.subTest(key=c["label"]):
                p = Probe(shore, i)
                self.assertEqual(p.request["path"], [c["source"], c["target"]])
                self.assertEqual(p.request["movement"], c["id"])
                self.assertEqual(p.request["id"], p.outcome["id"])
                self.assertEqual(p.end + 1, p.outcome["travel"])
                self.assertEqual(p.left.points[-1], p.right.points[0])
                self.assertEqual([list(v) for v in p.points], c["points"])
                self.assertAlmostEqual(p.seam, p.left.length)
                self.assertAlmostEqual(p.length, p.left.length + p.right.length)
                self.assertLess(p.enter, p.clear)
                self.assertEqual(p.rows[p.enter - 1]["held"], [p.left.id])
                self.assertEqual(p.rows[p.clear]["held"], [p.right.id])
                self.assertLess(p.rows[p.enter - 1]["distance"], p.seam)
                self.assertGreaterEqual(p.rows[p.enter]["distance"], p.seam)
                self.assertLess(p.rows[p.clear - 1]["distance"] - 14, p.seam)
                self.assertGreaterEqual(p.rows[p.clear]["distance"] - 14, p.seam)
                for v in p.rows[p.enter : p.clear]:
                    self.assertEqual(v["held"], [p.left.id, p.right.id])
                    self.assertEqual(v["key"], p.right.key)
                for a, b in pairwise(p.rows):
                    self.assertAlmostEqual(
                        b["distance"] - a["distance"], b["speed"], places=6
                    )
                    self.assertLessEqual(
                        dist(a["front"], b["front"]), b["speed"] + 1e-6
                    )
                    self.assertLessEqual(dist(a["rear"], b["rear"]), b["speed"] + 1e-6)
                    self.assertEqual(
                        b["front"][0] > a["front"][0], c["direction"] == "east"
                    )
                last = p.rows[-1]
                self.assertLess(last["distance"] - 14, p.length)
                self.assertGreaterEqual(last["distance"] + last["speed"] - 14, p.length)

    def test_stable_workers_and_probes(self):
        for seed in (42, 7):
            a, b = Run(seed), Run(seed, workers=2)
            self.assertEqual(list(a.turns()), list(b.turns()))
            self.assertEqual(
                a.holds,
                {"entry": 128, "deck": 132, "exit": 271, "street": 275, "final": 390},
            )
            events = Counter()
            seen = set()
            for t in range(a.end + 1):
                f = a.sample(t)
                self.assertEqual(len(f["vehicles"]) + f["completed"], 2)
                for v in f["vehicles"]:
                    seen.add(v["id"])
                    self.assertEqual(v["id"], a.probes[v["slot"]].request["id"])
                for e in f["events"]:
                    events[e["event"]] += 1
            self.assertEqual(len(seen), 2)
            self.assertEqual(events, Counter(depart=2, enter=2, release=2, complete=2))
            self.assertEqual(a.sample(390)["completed"], 2)
        self.assertNotEqual(
            Run().probes[0].request["id"], Run(7).probes[0].request["id"]
        )
        for workers in (0, 3, True):
            with self.assertRaises(ValueError):
                Run(workers=workers)

    def test_window_keeps_recording_and_finds_the_first_change(self):
        with tempfile.TemporaryDirectory() as root:
            study = Study(directory=root)
            p = Playback(study, root)
            path = p.trace.turn_path
            assert path is not None
            original = path.read_bytes()
            self.assertEqual(original, b"".join(Run().turns()))
            p.speed = 4
            for phase, step in study.holds.items():
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, step)
                self.assertEqual(p.payload()["sf"]["phase"], phase)
            for i in range(12):
                p.select(i)
                self.assertEqual(p.payload()["sf"]["index"], i)
            for fault in (True, False):
                p.audit(fault)
                state = p.payload()["sf"]
                self.assertEqual(state["uncertain"], 12)
                for k in ("missing", "extra", "illegal"):
                    self.assertEqual(state[k], int(fault))
            check = study.verify(path)
            self.assertTrue(check["passed"])
            p.verified(check)
            p.close()
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), original
            )
            rows = original.splitlines(keepends=True)
            record = json.loads(rows[128])
            record["state"]["sample"]["vehicles"][0]["held"].pop(0)
            rows[128] = json_bytes(record) + b"\n"
            copy = Path(root) / "changed.jsonl"
            copy.write_bytes(b"".join(rows[:-1]))
            failure = study.verify(copy)
            self.assertFalse(failure["passed"])
            self.assertEqual(failure["first"]["tick"], 128)
            self.assertIn("held", failure["first"]["field"])
            rows[128] = b"broken\n"
            copy.write_bytes(b"".join(rows))
            self.assertEqual(study.verify(copy)["first"]["record"], 129)
