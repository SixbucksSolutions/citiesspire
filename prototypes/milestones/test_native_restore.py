"""Verify the independent Rust resume and the diagnostic window contract."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from native_corridor_reference import reference
from native_corridor_study import vehicle
from native_restore_demo import TABS, NativeRestoreWindow
from native_restore_playback import Playback
from native_restore_study import AFTER, END, FIRST, GATE, Study, checkpoint_path
from native_restore_telemetry import safe_fields
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from turn_export import records


class RestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.root = cls.folder / "native"
        cls.s = Study(directory=cls.folder / "differences", export=cls.root)

    def setUp(self):
        self.s.mode = "clean"
        self.s.slot = 101

    def test_checkpoint_and_complete_suffix_against_accepted_reference(self):
        expected = list(reference("held"))
        self.assertEqual(len(expected), END + 1)
        self.assertEqual(
            (self.root / "uninterrupted.jsonl").read_bytes(), b"".join(expected)
        )
        self.assertEqual(
            (self.root / "resumed.jsonl").read_bytes(), b"".join(expected[FIRST:])
        )
        self.assertEqual(self.s.clean["matched"], 716)
        self.assertEqual(self.s.clean["bytes"], sum(map(len, expected[FIRST:])))
        self.assertEqual(self.s.saved["after"], AFTER)
        self.assertEqual(
            self.s.saved["commands"],
            [{"open": "west", "step": 800}, {"open": "east", "step": 980}],
        )
        self.assertEqual(len(self.s.saved["claims"]), 22)
        self.assertEqual(
            [v["slot"] for v in self.s.saved["demand"] if v["arrival"] > AFTER], [8, 9]
        )
        a = vehicle(self.s.sample(AFTER), 101)
        b = vehicle(self.s.sample(FIRST), 101)
        assert a and b
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["held"], b["held"])
        self.assertEqual(len(b["held"]), 4)
        self.assertGreater(b["x"], a["x"])
        self.assertTrue(self.s.trips[101]["driver"]["id"].startswith("citizen_"))
        self.assertEqual(self.s.payload(458)["truck_claims"], 1)
        self.assertEqual(self.s.payload(END)["completed"], 26)

    def test_command_is_the_first_difference(self):
        d = self.s.difference
        self.assertEqual((d["tick"], d["record"], d["substep"]), (GATE, 562, 8))
        self.assertEqual(d["field"], "state.sample.counts.queued")
        self.assertEqual((d["expected"], d["actual"]), (3, 6))
        self.assertIn(self.s.trips[0]["id"], d["vehicle_ids"])
        late = (self.root / "delayed.jsonl").read_bytes().splitlines(keepends=True)
        clean = (self.root / "resumed.jsonl").read_bytes().splitlines(keepends=True)
        self.assertEqual(late[:561], clean[:561])
        self.assertNotEqual(late[561], clean[561])
        self.assertFalse(self.s.late["receiver"]["open"])
        self.assertTrue(self.s.sample(GATE)["receiver"]["open"])
        self.assertEqual(
            json.loads(late[-1])["state"]["sample"]["counts"]["completed"], 26
        )

    def test_camera_and_changed_preview_leave_the_clean_files_unchanged(self):
        p = Playback(self.s, self.folder)
        try:
            path = p.trace.turn_path
            assert path is not None
            saved = checkpoint_path(path)
            raw = path.read_bytes()
            self.assertEqual(p.step, AFTER)
            self.assertFalse(p.running)
            self.assertEqual(saved.read_bytes(), self.s.checkpoint)
            self.assertEqual(raw, (self.root / "uninterrupted.jsonl").read_bytes())
            p.speed = 4
            for stop in list(self.s.holds.values())[1:]:
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, stop)
            p.preview()
            self.assertEqual(p.step, GATE)
            self.assertEqual(p.payload()["native_restore"]["branch_matched"], 561)
            self.assertEqual(p.payload()["native_restore"]["delayed"], 1)
            p.seek(GATE)
            self.assertEqual(p.payload()["native_restore"]["branch_passed"], 1)
            self.assertEqual(raw, path.read_bytes())
            self.assertEqual(
                raw, b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path))
            )
            self.assertTrue(self.s.verify(path)["passed"])
            self.assertEqual(saved.read_bytes(), self.s.checkpoint)
            p.seek(END)
            old = p.trace
            p.play()
            self.assertEqual((p.step, p.trace.session_id), (AFTER, old.session_id))
            self.assertNotEqual(old.run_id, p.trace.run_id)
        finally:
            p.close()

    def test_damaged_recording_or_changed_save_cannot_pass(self):
        p = Playback(self.s, self.folder)
        path = p.trace.turn_path
        p.close()
        assert path is not None
        data = path.read_bytes()
        saved = checkpoint_path(path)
        lines = data.splitlines(keepends=True)
        f = json.loads(lines[419])
        f["state"]["sample"]["counts"]["queued"] += 1
        lines[419] = json_bytes(f) + b"\n"
        path.write_bytes(b"".join(lines))
        result = self.s.verify(path)
        self.assertFalse(result["passed"])
        self.assertEqual(result["first"]["tick"], 419)
        evidence = Path(result["first"]["evidence"])
        self.assertEqual((evidence / "actual.jsonl").read_bytes(), lines[419])
        self.assertEqual(json.loads((evidence / "summary.json").read_bytes()), result)
        path.write_bytes(data)
        saved.write_bytes(self.s.checkpoint[:200])
        with self.assertRaises(subprocess.CalledProcessError) as caught:
            self.s.verify(path)
        self.assertNotEqual(caught.exception.returncode, 0)

    def test_labels_trace_and_evidence(self):
        app = NativeRestoreWindow.__new__(NativeRestoreWindow)
        app.study = self.s
        app.view = Mock()
        app.scale = 1
        app.buttons = []
        app.title = "Rust restore"
        app.proof = None
        p = app.p = Playback(self.s, self.folder)
        try:
            reader = PlaytestReader(self.folder, p.trace.session_id)
            self.assertIn("native_restore_step=418", " ".join(reader.poll()))
            app.draw()
            p.preview()
            app.draw()
            drawn = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
            self.assertIn("0.12 units/step", drawn)
            self.assertIn("0.00 units/step", drawn)
            run, state = _snapshot(
                SimpleNamespace(p=p), "native_restore", p.trace.run_id
            )
            self.assertEqual((state["phase"], state["detected"]), ("difference", 1))
            log = ClickLog(self.folder, p.trace.session_id)
            for label in (*TABS, "Play", "Check replay"):
                action = _label(label)
                assert action is not None
                log.emit(
                    run_id=run,
                    demo="native_restore",
                    surface="main",
                    button=1,
                    x=5,
                    y=5,
                    action=action,
                    state=state,
                )
            self.assertTrue(ClickReader(self.folder, p.trace.session_id).poll())
            self.assertFalse(
                safe_fields(
                    {
                        "first": "bad",
                        "path": "private",
                        "slot": 6,
                        "phase": "unsafe",
                        "step": True,
                    }
                )
            )
            p.verified(self.s.clean)
            live = " ".join(reader.poll())
            self.assertIn("native_restore_verified=1", live)
            self.assertIn("native_restore_branch_matched=561", live)
            self.assertIn("native_restore_matched=716", live)
            _, actual = _snapshot(app, "native_restore", run)
            self.assertEqual((actual["branch_passed"], actual["passed"]), (0, 1))
            p.seek(END)
            p.verified({"matched": 0, "total": 716, "passed": False})
            _, actual = _snapshot(app, "native_restore", run)
            self.assertEqual((actual["branch_passed"], actual["passed"]), (1, 0))
            self.assertIn("native_restore_passed=0", " ".join(reader.poll()))
        finally:
            p.close()
