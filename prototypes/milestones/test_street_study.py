"""Street lab preview, land, trip and replay integration."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from playtest_events import PlaytestReader
from street_catalog import KEYS, PARCELS, load
from street_demo import StreetWindow, itinerary
from street_playback import Playback
from street_study import Editor, Study, verify


class StreetStudyTests(unittest.TestCase):
    def test_impact_and_access_use_the_same_frozen_demand(self):
        original = Study()
        for key in KEYS:
            with self.subTest(key=key):
                s = Study(key=key)
                result = s.report()
                self.assertEqual(s.arm.requests, original.arm.requests)
                self.assertEqual(result["plan"]["completed"], 56)
                for trip in result["requests"]:
                    self.assertEqual(trip["plan"]["id"], trip["base"]["id"])
                    self.assertEqual(list(trip["preview"]), trip["plan"]["path"])
                for kind in ("car", "truck", "all"):
                    row = s.groups[kind]
                    self.assertEqual(
                        row["paired"], row["faster"] + row["slower"] + row["same"]
                    )
                    diffs = [
                        s.base.outcomes[i]["travel"] - s.arm.outcomes[i]["travel"]
                        for i in s.slots[kind]
                    ]
                    self.assertEqual(row["net_saved"], sum(diffs))
                self.assertEqual(
                    s.groups["all"]["net_saved"],
                    s.groups["car"]["net_saved"] + s.groups["truck"]["net_saved"],
                )
                self.assertEqual(verify(s), s.arm.end + 1)

    def test_widening_accounts_for_land_and_keeps_untouched_ids(self):
        wide = Study(key="wide")
        self.assertEqual(
            (wide.removed, wide.affected, wide.impact.extra_area), (8, 12, 1000)
        )
        self.assertEqual(len(wide.street.lanes), 4)
        self.assertEqual(wide.groups["all"]["net_saved"], 98)
        affected = {p.id for p in wide.impact.affected}
        lost = {p.building_id for p in wide.impact.removed}
        self.assertTrue(all(p.id in affected for p in PARCELS if p.building_id in lost))
        self.assertEqual(set(wide.setup()["layout"]["removed"]), lost)
        for key, link in wide.base.network.links.items():
            self.assertEqual(wide.arm.network.links[key].id, link.id)
        self.assertEqual(
            set(wide.arm.network.links) - set(wide.base.network.links), {"ab2", "ba2"}
        )

    def test_lost_access_is_not_a_travel_time_saving(self):
        blocked = Study(key="local", bypass=False)
        detoured = Study(key="local")
        self.assertEqual(
            (detoured.removed, detoured.affected, detoured.impact.extra_area), (0, 0, 0)
        )
        self.assertEqual(detoured.local, [6, 10])
        lost = {
            k for k, out in blocked.arm.outcomes.items() if out["status"] == "unserved"
        }
        self.assertEqual(
            lost, {k for k, out in detoured.arm.outcomes.items() if out["detour"]}
        )
        self.assertEqual(len(lost), 7)
        self.assertTrue(
            all(
                not blocked.by_slot[k]["local"]
                and blocked.by_slot[k]["kind"] == "truck"
                for k in lost
            )
        )
        self.assertEqual(blocked.groups["all"]["paired"], 49)
        self.assertEqual(blocked.groups["truck"]["plan"]["unserved"], 7)
        self.assertTrue(all(blocked.arm.outcomes[k]["travel"] is None for k in lost))
        self.assertEqual(itinerary(blocked, blocked.probe), "No legal route")
        self.assertIn("Bypass", itinerary(detoured, detoured.probe))
        self.assertIn("Lane", itinerary(detoured, 6))
        self.assertLess(blocked.arm.end, blocked.end)
        self.assertEqual(blocked.sample(blocked.end), blocked.sample(blocked.arm.end))

    def test_cancel_restores_exact_clock_trace_selection_and_buildings(self):
        with tempfile.TemporaryDirectory() as folder:
            ui = StreetWindow.__new__(StreetWindow)
            ui.timer = None
            ui.draw = Mock()
            ui.editor = Editor()
            original = ui.editor.active
            ui.p = Playback(original, folder)
            try:
                ui.seek(15)
                old = ui.p.trace
                slot = ui.p.slot
                assert old.path is not None
                saved = old.path.read_bytes()
                ui.preview("wide", True)
                ui.follow(local=True)
                ui.seek(60)
                ui.play()
                self.assertEqual(ui.editor.shown.removed, 8)
                self.assertIs(ui.editor.active, original)
                self.assertNotEqual(slot, ui.slot)
                ui.cancel()
                self.assertIs(ui.editor.shown, original)
                self.assertEqual(ui.slot, slot)
                self.assertEqual(old.path.read_bytes(), saved)
                self.assertEqual(ui.p.tick, 15)
                self.assertEqual(ui.editor.active.removed, 0)
                ui.preview("wide", True)
                proposal = ui.editor.pending
                ui.apply()
                self.assertIs(ui.editor.active, proposal)
                self.assertEqual(ui.editor.active.removed, 8)
                self.assertEqual(ui.p.tick, 0)
                self.assertEqual(old.session_id, ui.p.trace.session_id)
                self.assertNotEqual(old.run_id, ui.p.trace.run_id)
                ui.preview("base", True)
                ui.apply()
                self.assertEqual(ui.editor.active.removed, 0)
            finally:
                ui.p.finish("window_close")

    def test_custom_definition_is_pinned_for_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "user.json"
            data = load("custom").snapshot()
            data["name"] = "Freight experiment"
            data["parts"][1]["access"] = "all"
            path.write_text(json.dumps(data), encoding="utf8")
            e = Editor(custom=path)
            e.preview("custom", True)
            plan = e.apply()
            path.write_text("{}", encoding="utf8")
            self.assertEqual(plan.street.name, "Freight experiment")
            self.assertEqual(plan.setup()["layout"]["definition"], data)
            self.assertEqual(verify(plan), plan.arm.end + 1)
            with self.assertRaises(ValueError):
                e.preview("custom", True)
            self.assertIs(e.shown, plan)

    def test_every_plan_matches_headless_after_seeks(self):
        for key in KEYS:
            for bypass in (False, True):
                with (
                    self.subTest(key=key, bypass=bypass),
                    tempfile.TemporaryDirectory() as folder,
                ):
                    s = Study(key=key, bypass=bypass)
                    p = Playback(s, folder)
                    assert p.session is not None
                    reader = PlaytestReader(Path(folder), p.session)
                    p.toggle()
                    p.seek(s.end, guided=True)
                    self.assertEqual(p.tick, s.holds[0])
                    self.assertFalse(p.running)
                    p.seek(1)
                    p.seek(s.end)
                    self.assertTrue(p.complete)
                    assert p.trace.turn_path is not None
                    self.assertEqual(
                        p.trace.turn_path.read_bytes(), b"".join(s.turns())
                    )
                    self.assertIsNone(p.trace.turn_error)
                    self.assertTrue(
                        any("complete" in m and key in m for m in reader.poll())
                    )
                    self.assertEqual(p.current["tick"], s.arm.end)

    def test_mismatch_retains_evidence(self):
        s = Study(key="local")
        with tempfile.TemporaryDirectory() as folder:
            s.arm.frames[5]["counts"]["queued"] = -1
            with self.assertRaisesRegex(ValueError, "Mismatch at tick 5"):
                verify(s, evidence=folder)
            (saved,) = Path(folder).iterdir()
            a, b = [
                json.loads((saved / name).read_bytes())
                for name in ("reference.jsonl", "candidate.jsonl")
            ]
            self.assertEqual(a["tick"], 5)
            self.assertNotEqual(a, b)
