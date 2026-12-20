"""Reference joins, clearance, data integrity and native crossing controls."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from coverage_network import Corridor
from demo_clicks import _label, _snapshot
from intake_study import WINDOW, build
from native_corridor_demo import NativeCorridorWindow
from native_corridor_inventory import inventory
from native_corridor_map import (
    ISLAND_E,
    ISLAND_W,
    LEFT,
    OAK,
    RIGHT,
    SCALE,
    SF,
    ramp,
    track,
)
from native_corridor_playback import Playback
from native_corridor_study import MODES, Study, native, vehicle
from native_corridor_telemetry import safe_fields
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from turn_export import records


class CorridorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.exe = build()
        cls.s = Study(executable=cls.exe, directory=cls.root)

    def setUp(self):
        self.s.select("held")
        self.s.slot = 0

    def test_graph_matches_prescribed_and_actual_inventory(self):
        graph = Corridor(42)
        fixture = Path(__file__).parent / "fixtures" / "corridor-v1.json"
        self.assertEqual(json.loads(fixture.read_bytes()), inventory(graph))
        data = self.s.setup()["layout"]
        self.assertTrue(data["estimated"])
        self.assertEqual(
            [len(data[k]) for k in ("links", "moves", "paths", "sources", "sinks")],
            [87, 76, 37, 24, 16],
        )
        self.assertEqual(data["paths"], [list(p) for p in graph.paths])
        self.assertTrue(all(graph.graph.legal(tuple(path)) for path in data["paths"]))
        self.assertFalse(any("surface.crossing.1" in p for p in data["paths"]))
        self.assertEqual(len({r["driver"]["id"] for r in self.s.trips.values()}), 26)
        self.assertTrue(
            all(r["driver"]["id"].startswith("citizen_") for r in self.s.trips.values())
        )
        with self.assertRaises(ValueError):
            self.s.select("closed")
        for args in (["held", "3"], ["both", "1"], ["open", "0"]):
            proc = subprocess.run(
                [self.exe, "--corridor", *args],
                capture_output=True,
                check=False,
                timeout=15,
                creationflags=WINDOW,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, b"")

    def test_each_movement_and_each_trip_is_accounted_for(self):
        sections = set()
        for mode in MODES:
            self.s.select(mode)
            retired = set()
            identities = set()
            for step, f in enumerate(self.s.frames[mode]):
                c = f["counts"]
                self.assertEqual(
                    c["requested"], c["active"] + c["offmap"] + c["completed"]
                )
                self.assertEqual(c["completed"] + c["unfinished"], 26)
                self.assertEqual(f["step"], step)
                live = set()
                for v in f["vehicles"]:
                    slot = v["slot"]
                    self.assertNotIn(slot, retired | live)
                    self.assertEqual(self.s.trips[slot]["id"], v["id"])
                    live.add(slot)
                    identities.add(v["id"])
                    self.assertTrue(v["held"])
                    self.assertEqual(len(v["held"]), len(set(v["held"])))
                    sections.add(v["section"])
                for event in f["events"]:
                    if event["event"] == "complete":
                        slot = event["slot"]
                        self.assertNotIn(slot, live | retired)
                        self.assertEqual(step, self.s.results[slot]["exit_step"])
                        retired.add(slot)
                self.assertEqual(len(retired), c["completed"])
                self.assertEqual(len(live), c["active"])
            self.assertEqual(retired, set(self.s.trips))
            self.assertEqual(len(identities), 26)
            self.assertEqual(self.s.frames[mode][-1]["vehicles"], [])
        self.assertTrue(
            {"east.ybi.exit", "east.ybi.entry", "east.branch.1", "west.sf.ramp.1"}
            <= sections
        )
        for side in ("east", "west"):
            for lane in range(1, 6):
                self.assertIn(f"{side}.deck.D{lane}.part.1", sections)

    def test_no_shortcut_and_the_truck_claims_four_sections(self):
        graph = Corridor()
        f = self.s.sample(418)
        truck = vehicle(f, 101)
        assert truck is not None
        expected = [
            graph.links[f"west.deck.D{n}.part.{i}"].id for n in (4, 3) for i in (2, 3)
        ]
        self.assertEqual(truck["held"], expected)
        self.assertEqual(truck["lanes"], [4, 3])
        clear = vehicle(self.s.sample(458), 101)
        assert clear is not None
        self.assertEqual(clear["lanes"], [3])
        self.assertEqual(self.s.trips[101]["destination"], "west.sf.ramp.1")
        self.assertEqual(self.s.results[101]["destination"], "west.sf.ramp.1")
        self.assertIsNone(graph.graph.route("west.meter.11", "west.sf.ramp.1"))
        island = vehicle(self.s.sample(244), 0)
        assert island is not None
        self.assertEqual(len(island["held"]), 2)

    def test_only_the_six_receiving_trips_pay_the_delay(self):
        held, opened = (self.s.frames[k] for k in ("held", "open"))
        self.assertEqual((len(held), len(opened)), (1135, 978))

        def others(frame):
            return [v for v in frame["vehicles"] if v["slot"] not in (0, 1, 3, 5, 7, 9)]

        for i, f in enumerate(opened):
            self.assertEqual(others(held[i]), others(f))
        for i in (738, 869, 980):
            self.assertEqual(held[i]["receiver"]["used"], 3)
        self.assertEqual(held[869]["receiver"]["deck_queue"], 3)
        self.assertTrue(held[980]["receiver"]["open"])
        self.assertEqual(held[994]["receiver"]["cleared"], [0])
        self.assertEqual(held[998]["receiver"]["entered"], [5])
        delta = {
            a["slot"]: a["travel"] - b["travel"]
            for a, b in zip(held[-1]["outcomes"], opened[-1]["outcomes"], strict=True)
        }
        self.assertEqual({k for k, v in delta.items() if v}, {0, 1, 3, 5, 7, 9})
        self.assertEqual((delta[0], delta[101], sum(delta.values())), (579, 0, 1739))
        self.assertEqual(self.s.report()["open"]["peak_deck_queue"], 0)

    def test_window_restart_inspector_and_saved_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Playback(self.s, tmp)
            session = p.trace.session_id
            reader = PlaytestReader(Path(tmp), session)
            try:
                self.assertIn("native_corridor_step=0", " ".join(reader.poll()))
                p.speed = 4
                for title, stop in list(self.s.holds.items())[1:]:
                    p.play()
                    while p.running:
                        p.advance()
                    self.assertEqual(
                        (p.step, p.payload()["native_corridor"]["phase"]),
                        (stop, title.lower().replace(" ", "_")),
                    )
                p.seek(869)
                before = p.trace
                p.focus(101)
                self.assertEqual(p.step, 869)
                self.assertEqual(p.trace, before)
                for mode in ("held", "open"):
                    p.gate(mode)
                    self.assertEqual(p.step, 869)
                    self.assertEqual(p.trace.session_id, session)
                    assert p.trace.turn_path is not None
                    raw = p.trace.turn_path.read_bytes()
                    self.assertEqual(raw, b"".join(native(self.exe, mode, 2)))
                    self.assertEqual(
                        raw,
                        b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)),
                    )
                    result = self.s.verify(p.trace.turn_path)
                    self.assertTrue(result["passed"])
                    p.verified(result)
                    self.assertIn("native_corridor_verified=1", " ".join(reader.poll()))
                self.assertNotEqual(before.run_id, p.trace.run_id)
                p.seek(p.end)
                p.play()
                self.assertTrue(p.running)
                self.assertEqual(p.step, 0)
                with self.assertRaises(ValueError):
                    p.focus(True)
                with self.assertRaises(ValueError):
                    p.gate("unknown")
            finally:
                p.close()

    def test_recording_damage_and_map_controls(self):
        lines = native(self.exe, "held", 1)
        bad = json.loads(lines[418])
        truck = vehicle(bad["state"]["sample"], 101)
        assert truck is not None
        truck["held"].pop()
        lines[418] = json_bytes(bad) + b"\n"
        path = self.root / "damaged.jsonl"
        path.write_bytes(b"".join(lines))
        result = self.s.verify(path)
        self.assertFalse(result["passed"])
        self.assertEqual(result["first"]["record"], 419)
        self.assertGreater(
            track(RIGHT, "east", 3) - track(RIGHT, "east", 2),
            track(OAK, "east", 3) - track(OAK, "east", 2),
        )
        self.assertLess(ISLAND_W + 51 * SCALE, ISLAND_E - 51 * SCALE)
        self.assertGreater(
            ramp(ISLAND_W + 50 * SCALE, "east", False), track(SF, "east", 5)
        )
        self.assertLess(track(LEFT, "west", 5), track(LEFT, "east", 1))
        with tempfile.TemporaryDirectory() as tmp:
            app = NativeCorridorWindow.__new__(NativeCorridorWindow)
            app.view = Mock()
            app.scale = 1
            app.buttons = []
            app.title = "Rust corridor"
            app.proof = None
            app.study = self.s
            p = app.p = Playback(self.s, tmp)
            try:
                p.seek(418)
                p.focus(101)
                app.draw()
                drawn = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
                self.assertTrue(any("4 section claims" in label for label in drawn))
                self.assertIn(self.s.trips[101]["driver"]["id"], drawn)
                run, state = _snapshot(
                    SimpleNamespace(p=p), "native_corridor", p.trace.run_id
                )
                self.assertEqual((state["slot"], state["truck_claims"]), (101, 4))
                log = ClickLog(Path(tmp), p.trace.session_id)
                for label in (
                    *self.s.holds,
                    "Open exit",
                    "Held exit",
                    "Truck 101",
                    "Car 0",
                    "Check replay",
                    "Car exit",
                ):
                    action = _label(label)
                    assert action is not None
                    log.emit(
                        run_id=run,
                        demo="native_corridor",
                        surface="main",
                        button=1,
                        x=5,
                        y=5,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(tmp), p.trace.session_id).poll())
                self.assertFalse(
                    safe_fields(
                        {
                            "slot": 1,
                            "driver": "unknown",
                            "phase": "foo",
                            "mode": "wrong",
                            "active": True,
                        }
                    )
                )
            finally:
                p.close()
