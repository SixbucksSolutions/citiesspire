"""Full reference parity and smaller negative controls for workday demand."""

import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from click_trace import ClickLog, ClickReader
from demo_clicks import _action, _label, _snapshot
from intake_study import WINDOW, build
from native_demand_demo import TABS, NativeDemandWindow
from native_demand_playback import Playback
from native_demand_study import END, STOPS, Study, checked, native
from native_demand_telemetry import safe_fields
from playtest_events import PlaytestReader
from sim_identity import json_bytes
from turn_export import records


class NativeDemandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.exe = build()
        cls.study = Study(42, executable=cls.exe, directory=cls.folder)

    def test_reference_all_trips_both_schedules_and_cutoffs(self):
        s = self.study
        self.assertEqual(len(s.frames), 289)
        self.assertEqual(
            [s.payload(i)["requests"] for i in STOPS.values()],
            [0, 263, 24084, 83521, 131625, 201076, 231000],
        )
        evening = s.sample(STOPS["evening"])
        self.assertEqual((evening["cars"], evening["trucks"]), (195_904, 5_172))
        self.assertEqual(s.sample(60)["hours"]["west"][4], 9368)
        self.assertEqual(s.sample(60)["hours"]["west"][5], 0)
        self.assertEqual(s.sample(168)["hours"]["east"][13], 8542)
        f = s.payload(END)
        self.assertEqual(
            (f["west"], f["east"], f["cars"], f["trucks"]),
            (117000, 114000, 225040, 5960),
        )
        self.assertEqual(f["until"], 86400)
        trip = s.sample(1)["last"]["west"]["truck"]
        self.assertEqual((trip["second"], trip["slot"]), (225, 94))
        self.assertEqual(
            trip["vehicle"]["id"], "vehicle_20e30f2a-a948-4f46-aebd-5eeeacbd3522"
        )
        self.assertEqual(
            trip["driver"]["id"], "citizen_af85210f-0ed2-4119-81f2-1dc421893e20"
        )
        self.assertEqual(trip["driver"]["created_tick"], 225)
        trip.clear()
        self.assertTrue(s.sample(1)["last"]["west"]["truck"])
        for bad in (-1, True, END + 1):
            with self.assertRaises(ValueError):
                s.sample(bad)

    def test_legacy_driver_recording_verifies_without_rewriting(self):
        legacy = Study(42, executable=self.exe, directory=self.folder, _legacy=True)
        self.assertNotIn("driver_type", legacy.setup()["inputs"])
        self.assertEqual(self.study.setup()["inputs"]["driver_type"], "citizen")
        self.assertEqual(
            legacy.frames[-1]["request_sha256"],
            "c4ae0fe82932ea1360c99a189a4f5290ea6f7c18740c8bd64bfe7b6f43798f82",
        )
        old = legacy.frames[1]["last"]["west"]["truck"]
        new = self.study.frames[1]["last"]["west"]["truck"]
        self.assertEqual(
            old["driver"]["id"], "driver_bd215f2e-6e24-4f12-b065-900187417053"
        )
        self.assertEqual({**old, "driver": new["driver"]}, new)
        saved = self.folder / "original.jsonl"
        before = b"".join(legacy.turns())
        saved.write_bytes(before)
        self.assertTrue(self.study.verify(saved)["passed"])
        self.assertEqual(saved.read_bytes(), before)

    def test_invalid_cli_before_emitting_rows(self):
        for args in (
            ["0"],
            ["3"],
            ["1", "--seed", str(2**53)],
            ["1", "--seed", "x"],
            ["2", "--unknown"],
        ):
            out = subprocess.run(
                [self.exe, "--workday", *args],
                capture_output=True,
                timeout=10,
                creationflags=WINDOW,
                check=False,
            )
            self.assertNotEqual(out.returncode, 0)
            self.assertEqual(out.stdout, b"")

    def test_first_failure_preserves_both_rows_even_at_eof(self):
        for values in ((b"a\n", b"b\n"), (b"b\n", b""), (b"", b"c\n")):
            good, damaged = values
            reference = [b"prefix\n"] + ([good] if good else [])
            wrong = [b"prefix\n"] + ([damaged] if damaged else [])
            for workers in (1, 2):
                with tempfile.TemporaryDirectory() as root:
                    it = checked(
                        reference,
                        wrong if workers == 1 else reference,
                        wrong if workers == 2 else reference,
                        root,
                    )
                    self.assertEqual(next(it), b"prefix\n")
                    with self.assertRaisesRegex(
                        ValueError, f"Request 2 differs with {workers}"
                    ):
                        next(it)
                    (evidence,) = Path(root).iterdir()
                    self.assertEqual((evidence / "reference.jsonl").read_bytes(), good)
                    self.assertEqual(
                        (evidence / "candidate.jsonl").read_bytes(), damaged
                    )

    def test_view_and_clicks_are_outside_committed_snapshot_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            app = NativeDemandWindow.__new__(NativeDemandWindow)
            app.study = self.study
            app.view = Mock()
            app.scale = 1
            app.title = "Rust demand"
            app.buttons = []
            app.pending = app.proof = None
            app.p = p = Playback(self.study, folder)
            trace = p.trace
            try:
                reader = PlaytestReader(Path(folder), trace.session_id)
                self.assertIn("native_demand_step=0", " ".join(reader.poll()))
                assert trace.turn_path is not None
                before = trace.turn_path.read_bytes()
                self.assertEqual(before, b"".join(self.study.turns()))
                p.play()
                p.speed = 4
                for phase, step in list(STOPS.items())[1:]:
                    while p.running:
                        p.advance()
                    self.assertEqual(
                        (p.step, p.payload()["native_demand"]["phase"]), (step, phase)
                    )
                    app.draw()
                    if not p.complete:
                        p.play()
                p.seek(1)
                p.select("east")
                p.select("truck")
                app.draw()
                trip = self.study.sample(1)["last"]["east"]["truck"]
                drawn = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
                self.assertIn(trip["driver"]["id"], drawn)
                self.assertIn("Citizen", drawn)
                self.assertNotIn("Driver", drawn)
                run, state = _snapshot(
                    SimpleNamespace(p=p), "native_demand", trace.run_id
                )
                self.assertEqual((state["side"], state["kind"]), ("east", "truck"))
                self.assertEqual(trace.turn_path.read_bytes(), before)
                self.assertEqual(
                    b"".join(json_bytes(t) + b"\n" for t in records(trace.path)), before
                )
                log = ClickLog(Path(folder), trace.session_id)
                for label in (
                    *TABS,
                    "Car",
                    "Truck",
                    "Westbound",
                    "Eastbound",
                    "Check replay",
                ):
                    action = _label(label)
                    assert action is not None
                    log.emit(
                        run_id=run,
                        demo="native_demand",
                        surface="main",
                        button=1,
                        x=2,
                        y=3,
                        action=action,
                        state=state,
                    )
                self.assertTrue(ClickReader(Path(folder), trace.session_id).poll())
                self.assertFalse(
                    safe_fields(
                        {
                            "driver": "private",
                            "kind": "arbitrary",
                            "until": 1,
                            "phase": "wrong",
                            "step": False,
                        }
                    )
                )
                p.verified({"passed": True, "matched": 289, "total": 289})
                self.assertIn("native_demand_verified=1", " ".join(reader.poll()))
                p.seek(END)
                p.play()
                self.assertNotEqual(p.trace.run_id, trace.run_id)
                assert p.trace.turn_path is not None
                self.assertEqual(p.trace.turn_path.read_bytes(), before)
            finally:
                p.close()

    def test_saved_replay_detects_changed_request_digest(self):
        path = self.folder / "changed.jsonl"
        lines = list(self.study.turns())
        changed = json.loads(lines[60])
        changed["state"]["sample"]["request_sha256"] = "0" * 64
        lines[60] = json_bytes(changed) + b"\n"
        path.write_bytes(b"".join(lines))
        with patch("native_demand_study.Study", return_value=self.study):
            result = self.study.verify(path)
        self.assertFalse(result["passed"])
        self.assertEqual(result["first"]["record"], 61)
        self.assertEqual(result["matched"], 288)


class VerificationTests(unittest.TestCase):
    def test_stalled_worker_is_reaped_before_eof(self):
        real = subprocess.Popen
        children = []

        def stall(*args, **kwargs):
            child = real(
                [sys.executable, "-B", "-c", "import time; time.sleep(15)"], **kwargs
            )
            children.append(child)
            return child

        with (
            patch("native_demand_study.subprocess.Popen", side_effect=stall),
            self.assertRaises(RuntimeError),
            native("unused", 42, 2, timeout=0.2) as lines,
        ):
            list(lines)
        self.assertIsNotNone(children[0].returncode)
        self.assertNotEqual(children[0].returncode, 0)

    def test_replay_failure_unlocks_controls_and_close_cancels_poll(self):
        app = NativeDemandWindow.__new__(NativeDemandWindow)
        app.root = Mock()
        app.root.after.return_value = "scheduled"
        app.pending = app.timer = None
        app.draw = Mock()
        app.reader = Mock()
        app.p = Mock()
        app.p.trace.turn_error = None
        app.p.trace.turn_path = "saved"
        app.study = Mock()
        app.pool = Mock()
        result = Future()
        app.pool.submit.return_value = result
        app.check()
        self.assertEqual(
            _action(app, "native_demand", SimpleNamespace(num=1), "main", 735, 23, 1),
            "busy",
        )
        app.play()
        app.p.play.assert_not_called()
        app.poll()
        self.assertEqual(app.timer, "scheduled")
        result.set_exception(ArithmeticError("test"))
        app.poll()
        self.assertIsNone(app.pending)
        self.assertIsNone(app.timer)
        assert app.proof is not None
        self.assertFalse(app.proof["passed"])
        app.p.verified.assert_called_once_with(app.proof)
        app.pool.submit.return_value = Future()
        app.check()
        app.close()
        app.root.after_cancel.assert_called_once_with("scheduled")
        app.p.close.assert_called_once()

    def test_close_reaps_both_blocked_replay_processes(self):
        real = subprocess.Popen
        started = Event()
        children = []

        def stall(*args, **kwargs):
            child = real(
                [sys.executable, "-B", "-c", "import time; time.sleep(15)"], **kwargs
            )
            children.append(child)
            if len(children) == 2:
                started.set()
            return child

        app = NativeDemandWindow.__new__(NativeDemandWindow)
        app.root = Mock()
        app.pending = app.timer = None
        app.draw = Mock()
        app.reader = Mock()
        app.p = Mock()
        app.p.trace.turn_error = None
        app.study = Study.__new__(Study)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        app.study.seed, app.study.exe = 42, "unused"
        app.study.directory = Path(temporary.name)
        app.p.trace.turn_path = app.study.directory / "turns.jsonl"
        app.p.trace.turn_path.write_bytes(b"")
        app.pool = ThreadPoolExecutor(max_workers=1)
        with patch("native_demand_study.subprocess.Popen", side_effect=stall):
            try:
                app.check()
                self.assertTrue(started.wait(4))
                task = app.pending
                assert task is not None
                self.assertFalse(task.done())
            finally:
                app.close()
            with self.assertRaises(RuntimeError):
                task.result(timeout=4)
        self.assertEqual(len(children), 2)
        for child in children:
            self.assertIsNotNone(child.returncode)
            self.assertNotEqual(child.returncode, 0)
