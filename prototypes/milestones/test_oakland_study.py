"""Both shore orientations, inventory completeness and deterministic probes."""

import hashlib
import json
import unittest
from copy import deepcopy
from itertools import pairwise
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory

from oakland_network import Shore, damaged_copy
from oakland_playback import Playback
from oakland_study import Probe, Run, Study
from path_rules import Network
from sf_study import Run as SFRun
from shore_graph import LOWER, through
from shore_inventory import inventory
from shore_view import description, detail
from sim_identity import json_bytes, parse_id
from turn_export import records
from twoway_flow import DECK_END, Corridor


class OaklandTests(unittest.TestCase):
    def test_bind_each_original_key_and_keep_deck_ids(self):
        source = inventory()
        graph = Shore()
        sf = SFRun().shore
        corridor = Corridor(42)
        self.assertEqual(set(graph.boundaries), {lane.key for lane in source.lanes})
        self.assertEqual(len(graph.links), 26)
        self.assertEqual(len({link.id for link in graph.links.values()}), 26)
        self.assertEqual(len({c["id"] for c in graph.connections}), 16)
        self.assertTrue(all(c["estimated"] for c in graph.connections))
        for lane in source.lanes:
            mapping = graph.boundaries[lane.key]
            self.assertEqual(mapping["source_id"], lane.id)
            if lane.role == "deck":
                n = int(lane.slot[1:])
                link = graph.links[lane.key]
                self.assertEqual(link.id, sf.links[lane.key].id)
                self.assertEqual(link.points, sf.links[lane.key].points)
                self.assertEqual(link.id, mapping["lane_id"])
                kind = "receiving" if lane.direction == "east" else "approach"
                self.assertEqual(
                    graph.links[through(lane.direction, n, "oakland")].id,
                    corridor.lanes[lane.direction, kind, n]["id"],
                )
            elif lane.shore == "oakland":
                self.assertEqual(mapping["lane_id"], lane.id)
            else:
                self.assertNotIn(lane.key, graph.links)
                self.assertNotIn("lane_id", mapping)
                self.assertTrue(mapping["boundary"])
        ramps = [c for c in graph.connections if c["ramp"] is not None]
        self.assertEqual(
            {c["id"] for c in ramps},
            {a["id"] for a in corridor.attachments if a["shore"] == "oakland"},
        )
        self.assertEqual([c["lane"] for c in ramps], [2, 3, 4, 2, 3, 4])
        for c in ramps:
            self.assertEqual(c["lane"], c["ramp"] + 1)
            self.assertEqual(c["join"][0], DECK_END)
            self.assertEqual(
                c["join"], c["points"][1 if c["direction"] == "east" else -2]
            )
            parse_id(c["id"], "movement")

    def test_route_matrix_and_visual_crossings(self):
        graph = Shore()
        allowed = set()
        for n in range(1, 6):
            allowed.add((f"east.deck.D{n}", f"east.oakland.receiving.{n}"))
            allowed.add((f"west.oakland.approach.{n}", f"west.deck.D{n}"))
        for n in range(1, 4):
            allowed.add((f"east.deck.D{n + 1}", f"east.oakland.ramp.{n}"))
            allowed.add((f"west.oakland.ramp.{n}", f"west.deck.D{n + 1}"))
        self.assertEqual(set(graph.movements), allowed)
        for left in (*graph.links, LOWER):
            for right in (*graph.links, LOWER):
                if left != right:
                    self.assertEqual(
                        graph.graph.route(left, right),
                        (left, right) if (left, right) in allowed else None,
                    )
        for offset in (0, 3):
            paths = graph.connections[offset : offset + 3]
            for points in zip(*(r["points"] for r in paths), strict=True):
                self.assertEqual(len({p[0] for p in points}), 1)
                self.assertTrue(points[0][1] < points[1][1] < points[2][1])

    def test_independent_negative_controls(self):
        shore = Shore()
        original = deepcopy(shore.graph.moves)
        report = shore.audit(damaged_copy(shore.graph))
        self.assertEqual(report["missing"], ["Entry 2 → L_W3"])
        self.assertEqual(report["extra"], ["L_E2 → Exit 2"])
        self.assertEqual(report["illegal"], ["L_E3 → lower road"])
        self.assertEqual(len(report["uncertain"]), 16)
        self.assertEqual(original, shore.graph.moves)
        for left, right in shore.movements:
            g = Network(shore.graph.links, original)
            g.moves[left] = tuple(k for k in g.moves[left] if k != right)
            self.assertEqual(len(shore.audit(g)["missing"]), 1)
            self.assertIsNone(g.route(left, right))
        shore.graph = damaged_copy(shore.graph)
        with self.assertRaises(ValueError):
            shore.require_coverage()
        with self.assertRaises(ValueError):
            Probe(shore, 4)
        with self.assertRaises(ValueError):
            shore.route(("east.deck.D2", "east.oakland.ramp.2"))

    def test_every_probe_follows_its_actual_path_and_releases_the_rear(self):
        shore = Shore()
        for index, c in enumerate(shore.connections):
            with self.subTest(movement=c["label"]):
                p = Probe(shore, index)
                self.assertEqual(p.request["path"], [c["source"], c["target"]])
                self.assertEqual(p.request["lane"], c["lane"])
                self.assertEqual(p.request["id"], p.outcome["id"])
                self.assertEqual(p.request["movement"], c["id"])
                self.assertEqual(p.left.points[-1], p.right.points[0])
                self.assertEqual([list(point) for point in p.points], c["points"])
                self.assertLess(p.enter, p.clear)
                for step, v in enumerate(p.rows):
                    held = []
                    if v["distance"] - 14 < p.seam:
                        held.append(p.left.id)
                    if v["distance"] >= p.seam:
                        held.append(p.right.id)
                    self.assertEqual(v["held"], held)
                    self.assertEqual(v["lane_id"], held[-1])
                    self.assertEqual(len(held) == 2, p.enter <= step < p.clear)
                    self.assertEqual(v["id"], p.request["id"])
                for a, b in pairwise(p.rows):
                    self.assertAlmostEqual(
                        b["distance"] - a["distance"], b["speed"], places=6
                    )
                    self.assertEqual(
                        b["front"][0] > a["front"][0], c["direction"] == "east"
                    )
                    for part in ("front", "rear"):
                        self.assertLessEqual(dist(a[part], b[part]), b["speed"] + 1e-6)
                last = p.rows[-1]
                self.assertLess(last["distance"] - 14, p.length)
                self.assertGreaterEqual(last["distance"] + last["speed"] - 14, p.length)
                self.assertEqual(p.outcome["status"], "completed")

    def test_route_label_at_each_end_and_each_selection(self):
        for shore in (Shore(), SFRun().shore):
            for movement in shore.connections:
                text = description(movement)
                self.assertIn("Bay Bridge", text)
                self.assertIn(" → ", text)
                self.assertIn("continues straight", detail(movement))
                self.assertNotIn("I-280", text)
                self.assertNotIn("I-880", text)
                if ".oakland.ramp." in movement["target"]:
                    self.assertIn("I-580 east", text.split(" → ")[1])
                elif ".oakland.ramp." in movement["source"]:
                    self.assertIn("I-580 west", text.split(" → ")[0])
                elif ".sf.ramp." in movement["source"]:
                    self.assertIn("Essex St", text.split(" → ")[0])
                elif ".sf.ramp." in movement["target"]:
                    self.assertIn("Fremont / Folsom", text.split(" → ")[1])
                else:
                    self.assertEqual(text.count("I-80"), 2)

    def test_worker_replay_and_pre_refactor_sf_recordings(self):
        # Recorded from accepted b50bbb0 before sharing the shore engine.
        for seed, digest in [
            (42, "5a887e70565d18cbe7b30a821b48e39841e21f02f0e3dfa46202811267df9ee5"),
            (7, "ca988794b8080382704df3d679ed4399d770f9c2605056845cd726f8fed7ea3a"),
        ]:
            for workers in (1, 2):
                actual = hashlib.sha256(
                    b"".join(SFRun(seed, workers=workers).turns())
                ).hexdigest()
                self.assertEqual(actual, digest)
            self.assertEqual(
                list(Run(seed).turns()), list(Run(seed, workers=2).turns())
            )
        self.assertNotEqual(
            Run(42).probes[0].request["id"], Run(7).probes[0].request["id"]
        )

    def test_navigation_and_perturbation_preserve_actual_recording(self):
        with TemporaryDirectory() as root:
            study = Study(directory=root)
            self.assertEqual(
                study.holds,
                {"entry": 87, "deck": 91, "exit": 271, "plaza": 275, "final": 348},
            )
            p = Playback(study, root)
            assert p.trace.turn_path is not None
            path = p.trace.turn_path
            expected = b"".join(Run().turns())
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(p.index, 4)
            p.speed = 4
            for name, step in study.holds.items():
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, step)
                f = p.payload()["oakland"]
                self.assertEqual(f["phase"], name)
                if name in ("entry", "exit"):
                    self.assertEqual(
                        f["west_held" if name == "entry" else "east_held"], 2
                    )
            for index in range(16):
                p.select(index)
                self.assertEqual(p.payload()["oakland"]["index"], index)
            for fault in (True, False):
                p.audit(fault)
                data = p.payload()["oakland"]
                self.assertEqual(data["uncertain"], 16)
                for key in ("missing", "extra", "illegal"):
                    self.assertEqual(data[key], int(fault))
            p.close()
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), expected
            )
            self.assertTrue(study.verify(path)["passed"])
            rows = expected.splitlines(keepends=True)
            record = json.loads(rows[87])
            record["state"]["sample"]["vehicles"][1]["held"].pop(0)
            rows[87] = json_bytes(record) + b"\n"
            copy = Path(root) / "copy.jsonl"
            copy.write_bytes(b"".join(rows[:-1]))
            failure = study.verify(copy)
            self.assertFalse(failure["passed"])
            self.assertEqual(failure["first"]["tick"], 87)
            self.assertIn("held", failure["first"]["field"])
