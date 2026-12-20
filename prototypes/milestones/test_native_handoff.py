"""Native team execution, Python parity and immutable viewer checks."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from busy_demo import TABS
from busy_flow import POLICIES, Run
from click_trace import ClickLog, ClickReader
from demo_clicks import _label, _snapshot
from intake_study import WINDOW, build
from native_handoff_demo import NativeHandoffWindow, point
from native_handoff_playback import Playback
from native_handoff_study import Study, receipts
from native_handoff_telemetry import safe_fields
from playtest_events import PlaytestReader
from replay_demo import CYAN
from sim_identity import json_bytes
from turn_export import records
from weave_flow import FORK, LENGTH


class HandoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.exe = build()
        cls.s = Study(
            directory=cls.root, executable=cls.exe, export=cls.root / "export"
        )

    def setUp(self):
        self.s.select(0)
        self.s.fault = None

    def test_all_schedules_match_accepted_control_including_final_ledger(self):
        s = self.s
        history = b"".join(Run("one", benchmark=False).turns())
        self.assertEqual(len(history), 2026301)
        for policy in POLICIES:
            self.assertEqual(
                (self.root / "export" / (policy + ".jsonl")).read_bytes(), history
            )
            self.assertEqual(s.audits[policy]["claims"], 776)
            self.assertEqual(s.audits[policy]["completed"], 30)
            self.assertEqual(
                len(s.audits[policy]["transfers"]), 0 if policy == "one" else 30
            )
            sample = s.traffic[policy][-1]["state"]["sample"]
            self.assertEqual(len(sample["outcomes"]), 30)
            self.assertTrue(all(t["status"] == "completed" for t in sample["outcomes"]))
            self.assertEqual(sample["counts"]["offmap"], 0)
        self.assertEqual(
            s.audits["shifted"]["moved_slots"], [0, 1, 2, 3, 4, 5, 6, 11, 17]
        )
        self.assertEqual(s.audits["fixed"]["moved_slots"], [])
        self.assertEqual(s.result["matched"], 764)

    def test_actual_both_claims_cross_at_commit_only(self):
        s = self.s
        for slot, mask, start, release, exit_step in (
            (0, 6, 226, 273, 394),
            (3, 12, 225, 265, 414),
        ):
            s.select(slot)
            self.assertEqual(
                (s.holds["reserve"], s.holds["release"], s.holds["exit"]),
                (start, release, exit_step),
            )
            begin = receipts(s.frame("shifted", start))[slot]["change_start"]
            for step in range(start, release):
                row = receipts(s.frame("shifted", step))[slot]
                self.assertEqual(row["change_start"], begin)
                self.assertEqual(row["executor"], int(step > 239))
                self.assertEqual(row["owner"], int(step >= 239))
                self.assertEqual(s.payload(step)["held"], mask)
            self.assertEqual(s.payload(release)["held"], 4)
            self.assertEqual(s.payload(exit_step)["owner"], -1)
            self.assertEqual(s.payload(exit_step)["held"], 0)
            for step in (238, 239, 240):
                data = s.payload(step)
                self.assertEqual((data["fixed_owner"], data["fixed_executor"]), (0, 0))
                self.assertEqual(data["fixed_held"], mask)
                self.assertEqual(data["boundary"], 180 if step >= 239 else 420)
                self.assertFalse(data["fault"])
            data = s.payload(239)
            self.assertEqual(
                (data["fixed_a"], data["fixed_b"], data["load_a"], data["load_b"]),
                (19, 0, 10, 9),
            )
            self.assertEqual(data["offmap"], 11)
            self.assertEqual(data["moved"], 9)

    def test_native_standalone_seed_and_exclusive_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            expected = b"".join(Run("one", seed=7, benchmark=False).turns())
            for mode in POLICIES:
                dst = folder / (mode + ".json")
                cmd = [self.exe, "--handoff", mode, "--seed", "7", "--audit", dst]
                good = subprocess.run(
                    cmd,
                    capture_output=True,
                    check=True,
                    creationflags=WINDOW,
                    timeout=45,
                )
                self.assertEqual(good.stdout, expected)
                original = dst.read_bytes()
                self.assertEqual(json.loads(original)["policy"], mode)
                duplicate = subprocess.run(
                    cmd,
                    capture_output=True,
                    check=False,
                    creationflags=WINDOW,
                    timeout=45,
                )
                self.assertNotEqual(duplicate.returncode, 0)
                self.assertFalse(duplicate.stdout)
                self.assertEqual(original, dst.read_bytes())
            for args in (
                ("--handoff-check", folder),
                ("--handoff", "bad"),
                ("--handoff", "one", "--seed", "wrong"),
            ):
                bad = subprocess.run(
                    [self.exe, *args],
                    capture_output=True,
                    check=False,
                    creationflags=WINDOW,
                    timeout=45,
                )
                self.assertNotEqual(bad.returncode, 0)
                self.assertFalse(bad.stdout)

    def test_replay_excludes_controls_fault_and_worker_metrics(self):
        s = self.s
        with tempfile.TemporaryDirectory() as d:
            p = Playback(s, d)
            trace = p.trace
            assert trace.turn_path is not None
            before = trace.turn_path.read_bytes()
            try:
                self.assertEqual(
                    before, (self.root / "export" / "one.jsonl").read_bytes()
                )
                for slot, lanes in ((0, [1, 2]), (3, [3, 2])):
                    p.select(slot)
                    p.seek(0)
                    p.speed = 4
                    for phase, step in s.holds.items():
                        p.play()
                        while p.running:
                            p.advance()
                        self.assertEqual(
                            (p.step, p.payload()["native_handoff"]["phase"]),
                            (step, phase),
                        )
                    p.test_loss()
                    self.assertEqual(p.step, 239)
                    self.assertEqual(
                        s.fault,
                        {"step": 239, "slot": slot, "expected": lanes, "observed": [2]},
                    )
                    self.assertEqual(
                        receipts(s.frame("shifted", 239))[slot]["lanes"], lanes
                    )
                    p.seek(239)
                    self.assertIsNone(s.fault)
                self.assertEqual(before, trace.turn_path.read_bytes())
                self.assertTrue(s.verify(trace.turn_path)["passed"])
                p.seek(p.end)
                p.play()
                self.assertNotEqual(trace.run_id, p.trace.run_id)
                self.assertEqual(trace.session_id, p.trace.session_id)
            finally:
                p.close()
            self.assertEqual(
                before, b"".join(json_bytes(row) + b"\n" for row in records(trace.path))
            )
            lines = before.splitlines(keepends=True)
            bad = json.loads(lines[239])
            car = next(v for v in bad["state"]["sample"]["vehicles"] if v["slot"] == 0)
            car["lanes"] = [2]
            lines[239] = json_bytes(bad) + b"\n"
            copy = Path(d) / "changed.jsonl"
            copy.write_bytes(b"".join(lines))
            mismatch = s.verify(copy)
            self.assertFalse(mismatch["passed"])
            self.assertEqual(mismatch["first"]["tick"], 239)
            self.assertTrue(Path(mismatch["first"]["evidence"]).exists())

    def test_projection_and_controls(self):
        self.assertEqual(point(FORK, 24, 0)[1], point(0, 24, 0)[1])
        self.assertGreater(point(LENGTH, 24, 0)[1], point(FORK, 24, 0)[1])
        self.assertEqual(point(0, 0, 0)[1], point(LENGTH, 0, 0)[1])
        app = NativeHandoffWindow.__new__(NativeHandoffWindow)
        app.view = Mock()
        app.scale = 1
        app.buttons = []
        app.title = "Rust handoff"
        app.proof = None
        app.study = self.s
        with tempfile.TemporaryDirectory() as folder:
            p = Playback(self.s, folder)
            app.p = p
            trace = p.trace
            reader = PlaytestReader(Path(folder), trace.session_id)
            try:
                self.assertIn("native_handoff_step=0", " ".join(reader.poll()))
                p.seek(239)
                p.select(3)
                app.draw()
                labels = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
                self.assertIn("Held lanes   2 + 3", labels)
                self.assertTrue(
                    any(
                        c.kwargs.get("outline") == CYAN
                        for c in app.view.create_rectangle.call_args_list
                    )
                )
                run, state = _snapshot(
                    SimpleNamespace(p=p), "native_handoff", trace.run_id
                )
                self.assertEqual((state["slot"], state["held"]), (3, 12))
                log = ClickLog(Path(folder), trace.session_id)
                for title in (
                    *TABS,
                    "Car 0",
                    "Car 3",
                    "Test loss",
                    "Restore",
                    "Check replay",
                ):
                    action = _label(title)
                    assert action is not None
                    log.emit(
                        run_id=run,
                        demo="native_handoff",
                        surface="main",
                        button=1,
                        x=2,
                        y=2,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(folder), trace.session_id).poll())
                self.assertFalse(
                    safe_fields({"slot": 1, "fault": 2, "held": 100, "secret": "word"})
                )
                p.verified(self.s.result)
                self.assertIn("native_handoff_verified=1", " ".join(reader.poll()))
                with self.assertRaises(ValueError):
                    p.select(True)
            finally:
                p.close()
