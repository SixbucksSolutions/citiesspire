"""End-to-end checks for the bridge reachability audit and the saved viewer."""

import json
import tempfile
import unittest
from copy import deepcopy
from itertools import pairwise, product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from coverage_audit import inspect, observations
from coverage_demo import CoverageWindow
from coverage_map import project
from coverage_playback import Playback
from coverage_probes import Probe
from coverage_study import Run, Study
from coverage_telemetry import PRESET_LABELS, STOPS, safe_fields
from demo_clicks import _label, _snapshot
from path_rules import Network
from playtest_events import PlaytestReader
from shore_graph import ESSEX, LOWER
from sim_identity import json_bytes
from turn_export import records


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.study = Study(directory=Path(temp.name))

    def setUp(self):
        self.study.fault = False
        self.study.select(self.study.presets["sf"])

    def test_legal_and_forbidden_pairs_on_both_shores(self):
        s = self.study
        c = s.corridor
        self.assertEqual(s.result["matched"], 643)
        self.assertTrue(s.result["passed"])
        self.assertEqual(
            (s.report["pairs"], s.report["routes"], s.report["grade_checks"]),
            (384, 37, 60),
        )
        self.assertEqual(len(s.report["denied_pairs"]), 347)
        self.assertFalse(s.report["disconnected"])
        self.assertFalse(s.report["unused"])
        for a, b in s.report["denied_pairs"]:
            self.assertIsNone(c.graph.route(a, b))
            with self.assertRaises(ValueError):
                Probe(c, (a, b), 0)
        # Every physically adjacent but unlisted lane combination must fail,
        # including wrong assignments at one-to-many junctions.
        for a, b in product(c.links.values(), repeat=2):
            if a.end == b.start and (a.key, b.key) not in c.movements:
                with self.assertRaises(ValueError):
                    Probe(c, (a.key, b.key), 0)
        for key in c.parents:
            for pair in ((key, LOWER), (LOWER, key)):
                with self.assertRaises(ValueError):
                    Probe(c, pair, 0)

    def test_every_seam_is_visited_and_all_bodies_clear(self):
        s = self.study
        self.assertEqual(s.crossings["covered"], 76)
        self.assertEqual(s.crossings["crossings"], 156)
        self.assertEqual(s.crossings["completed"], 37)
        self.assertEqual(
            {edge for path in s.corridor.paths for edge in pairwise(path)},
            set(s.corridor.movements),
        )
        self.assertEqual(len({p.request["id"] for p in s.probes}), 37)
        for p in s.probes:
            self.assertEqual(p.outcome["path"], p.request["path"])
            self.assertLess(p.rows[-1]["distance"] - 14, p.boundaries[-1])
            self.assertEqual(p.rows[-1]["held"], [p.sections[-1].id])
            self.assertEqual(next(p.events(p.end))["event"], "complete")
        self.assertFalse(s.sample(s.end)["vehicles"])
        corrupted = deepcopy(s.focus)
        corrupted.rows[s.holds["join"]]["held"].clear()
        probes = list(s.probes)
        probes[s.index] = corrupted
        self.assertTrue(observations(s.corridor, probes)["mismatches"])

    def test_equal_path_count_cannot_hide_a_missing_path(self):
        s = self.study
        bad = s.control
        self.assertEqual(bad["routes"], s.report["routes"])
        self.assertFalse(bad["passed"])
        for key in (
            "missing",
            "extra",
            "illegal",
            "missing_paths",
            "unexpected_paths",
            "unreachable",
        ):
            self.assertEqual(len(bad[key]), 1, key)
        self.assertEqual(bad["unreachable"], [(ESSEX, s.path[-1])])
        self.assertTrue(inspect(s.corridor, s.corridor.graph)["passed"])
        duplicate = Network(s.corridor.graph.links, s.corridor.graph.moves)
        duplicate.moves[ESSEX] *= 2
        self.assertEqual(inspect(s.corridor, duplicate)["extra"], [s.path[:2]])

    def test_exact_turns_and_first_corrupt_observation(self):
        study = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(study, folder)
            trace = p.trace
            try:
                reader = PlaytestReader(Path(folder), trace.session_id)
                self.assertIn("coverage_step=0", " ".join(reader.poll()))
                assert trace.turn_path is not None
                original = trace.turn_path.read_bytes()
                self.assertEqual(original, b"".join(Run().turns()))
                for idx in range(len(study.probes)):
                    p.select(idx)
                    p.speed = 4
                    for phase, at in study.holds.items():
                        p.play()
                        while p.running:
                            p.advance()
                        self.assertEqual(
                            (p.step, p.payload()["coverage"]["phase"]), (at, phase)
                        )
                p.inspect(fault=True, matrix=True)
                self.assertEqual(trace.turn_path.read_bytes(), original)
                self.assertTrue(study.verify(trace.turn_path)["passed"])
                p.inspect(fault=False, matrix=False)
                p.verified(study.result)
                self.assertIn("coverage_verified=1", " ".join(reader.poll()))
                p.play()
                self.assertNotEqual(p.trace.run_id, trace.run_id)
                self.assertEqual(p.trace.session_id, trace.session_id)
                assert p.trace.turn_path is not None
                self.assertEqual(p.trace.turn_path.read_bytes(), original)
            finally:
                p.close()
            self.assertEqual(
                original, b"".join(json_bytes(r) + b"\n" for r in records(trace.path))
            )
            lines = original.splitlines(keepends=True)
            copy = Path(folder) / "fault.jsonl"
            row = json.loads(lines[128])
            row["state"]["sample"]["vehicles"][0]["held"].clear()
            lines[128] = json_bytes(row) + b"\n"
            copy.write_bytes(b"".join(lines))
            mismatch = study.verify(copy)
            self.assertFalse(mismatch["passed"])
            self.assertEqual(mismatch["first"]["tick"], 128)
            self.assertTrue(Path(mismatch["first"]["evidence"]).exists())

    def test_map_and_diagnostics_follow_the_display_only(self):
        s = self.study
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(s, folder)
            log = ClickLog(Path(folder), p.trace.session_id)
            app = CoverageWindow.__new__(CoverageWindow)
            app.study = s
            app.view = Mock()
            app.buttons = []
            app.title = "Path audit"
            app.scale = 1
            app.proof = None
            app.p = p
            try:
                for key, index in s.presets.items():
                    p.select(index)
                    p.seek(s.holds["join"])
                    app.view.reset_mock()
                    app.draw()
                    texts = [
                        c.kwargs["text"] for c in app.view.create_text.call_args_list
                    ]
                    self.assertIn(PRESET_LABELS[key], texts)
                    self.assertIn("Rear clear", texts)
                    self.assertEqual(p.payload()["coverage"]["held"], 2)
                    self.assertIn("2D trace", texts)
                p.inspect(fault=True, matrix=True)
                app.view.reset_mock()
                app.draw()
                texts = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
                self.assertIn("Test copy", texts)
                self.assertIn("Show map", texts)
                for title in (
                    *PRESET_LABELS.values(),
                    *STOPS.values(),
                    "Destinations",
                    "Show map",
                    "Next path",
                    "Prev path",
                    "Test gaps",
                    "Restore",
                    "Check replay",
                ):
                    action = _label(title)
                    self.assertIsNotNone(action, title)
                    assert action is not None
                    run, state = _snapshot(
                        SimpleNamespace(p=p), "coverage", p.trace.run_id
                    )
                    self.assertEqual(state["fault"], 1)
                    self.assertEqual(state["matrix"], 1)
                    log.emit(
                        run_id=run,
                        demo="coverage",
                        surface="main",
                        button=1,
                        x=1,
                        y=1,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(folder), p.trace.session_id).poll())
                self.assertFalse(
                    safe_fields(
                        {
                            "phase": "unexpected",
                            "speed": 3,
                            "held": -1,
                            "secret": "skip",
                        }
                    )
                )
                with self.assertRaises(ValueError):
                    p.select(-1)
                with self.assertRaises(ValueError):
                    p.inspect(fault=1)
            finally:
                p.close()

    def test_projection_preserves_physical_seams_and_separates_mouths(self):
        c = self.study.corridor
        for a, b in c.movements:
            left, r = c.links[a], c.links[b]
            self.assertEqual(
                project(left.direction, left.points[-1]),
                project(r.direction, r.points[0]),
            )
        self.assertLess(project("west", (0, 408))[1] + 20, project("east", (0, 0))[1])
        for direction in ("west", "east"):
            exit_link = c.links[direction + ".ybi.exit"]
            entry_link = c.links[direction + ".ybi.entry"]
            self.assertGreater(
                abs(
                    project(direction, exit_link.points[-1])[0]
                    - project(direction, entry_link.points[0])[0]
                ),
                20,
            )
