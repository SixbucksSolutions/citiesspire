"""Both shore orientations, inventory completeness and deterministic probes."""

import hashlib
import json
import unittest
from copy import deepcopy
from itertools import combinations, pairwise
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory

from choice_flow import ACCEL, BRAKE, GAP
from oakland_flow import drive
from oakland_network import BYPASS, Shore, damaged_copy
from oakland_playback import Playback
from oakland_study import Probe, Run, Study
from path_rules import Network
from sf_study import Run as SFRun
from shore_graph import LOWER, through
from shore_inventory import inventory
from shore_view import description, detail
from sim_identity import json_bytes, parse_id
from turn_export import records
from twoway_flow import Corridor


class OaklandTests(unittest.TestCase):
    def test_bind_each_original_key_and_keep_deck_ids(self):
        source = inventory()
        graph = Shore()
        sf = SFRun().shore
        corridor = Corridor(42)
        self.assertEqual(set(graph.boundaries), {lane.key for lane in source.lanes})
        self.assertEqual(len(graph.links), 82)
        self.assertEqual(len({link.id for link in graph.links.values()}), 82)
        self.assertEqual(len({r["id"] for r in graph.routes}), 28)
        self.assertEqual(len({c["id"] for c in graph.connections}), 16)
        self.assertEqual(len(set(graph.movements.values())), 83)
        for row in graph.routes:
            parse_id(row["id"], "movement")
            self.assertTrue(row["estimated"])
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
                if n <= 3:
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
        self.assertEqual(
            set(range(28)), {r for c in graph.connections for r in c["routes"]}
        )

    def test_route_matrix_and_sides(self):
        shore = Shore()
        allowed = set()
        for path in shore.paths:
            allowed.update((a, b) for a, b in combinations(path, 2))
            self.assertTrue(shore.graph.legal(path))
        self.assertEqual(
            set(shore.movements), {p for path in shore.paths for p in pairwise(path)}
        )
        for a in (*shore.links, LOWER):
            for b in (*shore.links, LOWER):
                if a != b:
                    self.assertEqual(
                        shore.graph.route(a, b) is not None, (a, b) in allowed
                    )
        for left, right in shore.movements:
            self.assertNotEqual(
                {shore.links[left].role, shore.links[right].role}, {"ramp", "deck"}
            )
        for d, stations in (
            ("west", ((1820, 20), (1600, 16), (1280, 5))),
            ("east", ((1280, 5), (1500, 8), (1750, 8))),
        ):
            group = [r for r in shore.routes if r["direction"] == d]
            for x, count in stations:
                ys = [next(y for u, y in r["points"] if u == x) for r in group]
                self.assertEqual(len(set(ys)), count)
                self.assertEqual(ys, sorted(ys))
            # An inner plaza input can reach W3 after the two merges. The
            # approach itself still enters from the driver's left.
            self.assertEqual(
                {r["lane"] for r in group if r["road"] == "I-580"},
                {4, 5} if d == "east" else {3, 4, 5},
            )
        self.assertEqual(
            [r["road"] for r in shore.routes[:8]],
            ["I-80"] * 3 + ["I-580"] * 3 + ["I-880"] * 2,
        )

    def test_bypass_paths_and_right_side_rejoin(self):
        shore = Shore()
        paths = {r["path"][-3]: r for r in shore.routes if r["bypass_path"]}
        self.assertEqual(
            {k: v["road"] for k, v in paths.items()},
            {
                "west.plaza.1": "I-880",
                "west.plaza.2": "I-580",
                "west.plaza.19": "I-880 / W Grand",
                "west.plaza.20": "I-80",
            },
        )
        bypass = paths[BYPASS]["path"]
        self.assertEqual(bypass[0], through("west", 1, "oakland"))
        self.assertEqual(bypass[-1], "west.deck.D1")
        self.assertNotIn("west.fan.1", bypass)
        self.assertTrue(
            any(
                p[0] == bypass[0] and p[-1] == bypass[-1] and "west.fan.1" in p
                for p in shore.paths
            )
        )
        self.assertTrue(all(shore.route(r["path"]) for r in paths.values()))

    def test_independent_negative_controls(self):
        shore = Shore()
        original = deepcopy(shore.graph.moves)
        report = shore.audit(damaged_copy(shore.graph))
        self.assertEqual(report["missing"], ["Entry 2 → Fan 5"])
        self.assertEqual(report["extra"], ["E approach 2 → Exit 2"])
        self.assertEqual(report["illegal"], ["L_E3 → lower road"])
        self.assertEqual(len(report["uncertain"]), 28)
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
            Probe(shore, 22)
        with self.assertRaises(ValueError):
            shore.route(("east.deck.D2", "east.oakland.ramp.2"))

    def test_every_route_releases_only_when_rear_clears(self):
        shore = Shore()
        for index, c in enumerate(shore.routes):
            p = Probe(shore, index)
            drive([p])
            self.assertEqual(p.request["path"], c["path"])
            self.assertEqual(p.request["id"], p.outcome["id"])
            self.assertEqual(p.request["movement"], c["id"])
            self.assertEqual(p.outcome["delay"], 0)
            self.assertEqual([list(point) for point in p.points], c["points"])
            for step, v in enumerate(p.rows):
                held = [
                    s.id
                    for s in p.sections
                    if p.starts[s.key] <= p.solo[step] < p.starts[s.key] + s.length + 14
                ]
                self.assertEqual(v["held"], held)
                self.assertEqual(v["lane_id"], held[-1])
            self.assertLess(p.rows[-1]["distance"] - 14, p.length)
            self.assertGreaterEqual(p.solo[-1] - 14, p.length)

    def test_competitors_cause_delay_and_respect_headways(self):
        run = Run()
        final = run.sample(run.end)
        self.assertEqual(final["completed"], 9)
        self.assertEqual(final["delay"], {"east": 129, "west": 46})
        self.assertEqual(sum(o["travel"] - o["solo"] for o in final["outcomes"]), 175)
        self.assertEqual(
            {v["key"] for p in run.probes for v in p.rows if v["yielding"]},
            {
                "west.plaza.15",
                "west.plaza.6",
                "west.meter.11",
                "east.deck.D4",
                "east.gain.5",
            },
        )
        for p in run.probes:
            for a, b in pairwise(p.rows):
                self.assertAlmostEqual(
                    b["distance"] - a["distance"], b["speed"], places=6
                )
                self.assertLessEqual(b["speed"] - a["speed"], ACCEL + 1e-6)
                self.assertLessEqual(a["speed"] - b["speed"], BRAKE + 1e-6)
                for part in ("front", "rear"):
                    self.assertLessEqual(dist(a[part], b[part]), b["speed"] + 1e-6)
        for p, q in combinations(run.probes, 2):
            for a, b in zip(p.rows, q.rows, strict=False):
                for lane in set(a["held"]) & set(b["held"]):
                    key = next(k for k, s in run.shore.links.items() if s.id == lane)
                    diff = (
                        a["distance"] - p.starts[key] - (b["distance"] - q.starts[key])
                    )
                    self.assertGreaterEqual(
                        abs(diff) + 1e-6, GAP + (p if diff > 0 else q).body.length
                    )
        independent = [
            Probe(
                run.shore,
                p.request["slot"],
                kind=p.request["kind"],
                initial=p.request["initial_distance"],
            )
            for p in reversed(run.probes)
        ]
        drive(independent)
        self.assertEqual(
            [p.rows for p in independent], [p.rows for p in reversed(run.probes)]
        )

    def test_route_label_at_each_end_and_each_selection(self):
        for shore in (SFRun().shore,):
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
                {
                    "bypass": 65,
                    "entry": 109,
                    "yield": 115,
                    "meter": 189,
                    "merge": 212,
                    "deck": 336,
                    "exit": 373,
                    "plaza": 560,
                    "final": 857,
                },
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
                if name in ("meter", "exit"):
                    self.assertEqual(
                        f["west_held" if name == "meter" else "east_held"], 2
                    )
            for index in range(16):
                p.select(index)
                self.assertEqual(p.payload()["oakland"]["index"], index)
            for fault in (True, False):
                p.audit(fault)
                data = p.payload()["oakland"]
                self.assertEqual(data["uncertain"], 28)
                for key in ("missing", "extra", "illegal"):
                    self.assertEqual(data[key], int(fault))
            p.close()
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), expected
            )
            self.assertTrue(study.verify(path)["passed"])
            rows = expected.splitlines(keepends=True)
            record = json.loads(rows[189])
            record["state"]["sample"]["vehicles"][2]["held"].pop(0)
            rows[189] = json_bytes(record) + b"\n"
            copy = Path(root) / "copy.jsonl"
            copy.write_bytes(b"".join(rows[:-1]))
            failure = study.verify(copy)
            self.assertFalse(failure["passed"])
            self.assertEqual(failure["first"]["tick"], 189)
            self.assertIn("held", failure["first"]["field"])
