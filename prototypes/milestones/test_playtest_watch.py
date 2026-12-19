"""Use real run traces with a temporary profile and a fake chat endpoint."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

import playtest_watch as watch
from playtest_events import PlaytestReader
from test_bridge import HeadlessBridge


class WatchTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test-chat.txt"
        self.thread = str(uuid4())
        self.enterContext(patch.object(watch, "settings", return_value=self.path))
        self.enterContext(
            patch.object(
                watch, "executable", return_value=self.path.parent / "codex.exe"
            )
        )
        self.cli = self.enterContext(patch.object(watch.subprocess, "run"))
        self.cli.return_value.returncode = 0

    def test_off_by_default_and_bad_targets_fail_closed(self):
        for text in (None, "wrong", str(uuid4()) + " --something", ""):
            if text is not None:
                self.path.write_text(text)
            self.assertIsNone(watch.target())
        watch.configure(self.thread)
        self.assertEqual(watch.target(), self.thread)
        watch.configure(None)
        self.assertIsNone(watch.target())
        self.cli.assert_not_called()

    def test_guided_pause_complete_restart_and_close_drain(self):
        watch.configure(self.thread)
        app = HeadlessBridge.__new__(HeadlessBridge)
        app.trace_enabled = True
        app.trace_dir = self.path.parent
        HeadlessBridge.__init__(app)
        self.addCleanup(lambda: app.finish_trace("window_close"))
        reader = PlaytestReader(app.trace_dir, app.session_id)

        def morning(upgrade):
            app.act("surface")
            app.act("ramp")
            app.act(" ")
            app.step()
            yield False
            for _ in range(39):
                app.step()
            yield False
            if upgrade:
                app.act("freeway")
            app.act(" ")
            for _ in range(20):
                app.step()
            yield upgrade

        def play():
            yield from morning(False)
            app.act("restart")
            yield from morning(True)

        steps = play()
        reports = []
        watch.follow(reader, self.thread, lambda _: next(steps), reports.append)
        calls = self.cli.call_args_list
        self.assertEqual(len(calls), 4)
        self.assertEqual(reports.count("queued"), 4)
        messages = [call.args[0][-1] for call in calls]
        for pause in (messages[0], messages[2]):
            self.assertIn("exact button label", pause)
            self.assertIn("location on screen", pause)
            self.assertIn("No game controls or ticket changes", pause)
        self.assertIn("paused tick=40", messages[0])
        self.assertIn("bridge_stopped/onmap=20/21", messages[0])
        self.assertIn("complete tick=60", messages[1])
        self.assertIn("paused tick=40", messages[2])
        self.assertIn("baseline_completed=50 current_completed=70", messages[3])
        assert app.trace is not None
        self.assertIn(app.trace.run_id, messages[3])
        for call in calls:
            self.assertEqual(
                call.args[0][1:5], ["queue", "--thread", self.thread, "--message"]
            )
            self.assertNotIn("vehicles", call.args[0][-1])
            self.assertFalse(call.kwargs.get("shell"))
            self.assertGreater(call.kwargs["timeout"], 0)

    def test_disable_or_retarget_stops_delivery(self):
        reader = Mock()
        for replacement in (None, str(uuid4())):
            watch.configure(self.thread)

            def poll(new=replacement):
                watch.configure(new)
                return ["paused tick=10"]

            reader.poll.side_effect = poll
            watch.follow(reader, self.thread, lambda _: True, self.fail)
        self.cli.assert_not_called()

    def test_failures_do_not_retry_or_break_following(self):
        self.cli.side_effect = [
            subprocess.TimeoutExpired("codex", 8),
            FileNotFoundError(),
            Mock(returncode=1),
            Mock(returncode=0),
        ]
        watch.configure(self.thread)
        reader = Mock()
        reader.poll.side_effect = [
            ["paused tick=5", "complete tick=60"],
            ["closed", "complete"],
        ]
        reports = []
        watch.follow(reader, self.thread, lambda _: True, reports.append)
        self.assertEqual(
            reports, ["delivery uncertain", "CLI unavailable", "queue failed", "queued"]
        )
        self.assertEqual(self.cli.call_count, 4)

    @unittest.skipUnless(sys.platform == "win32", "Windows window ownership")
    def test_attachment_excludes_history_and_concurrent_duplicate(self):
        watch.configure(self.thread)
        reader = Mock(session_id=str(uuid4()))
        reader.poll.return_value = []
        path = self.path.with_name(f"playtest-{reader.session_id}.status")

        def stop(_):
            self.assertIn("watching", path.read_text(encoding="ascii"))
            with self.assertRaises(OSError):
                watch.watch(reader, self.thread, lambda _: True)
            return True

        watch.watch(reader, self.thread, stop, attach=True)
        self.assertFalse(path.with_suffix(".lock").exists())
        reader.skip_history.assert_called_once_with()
        self.cli.assert_not_called()


if __name__ == "__main__":
    unittest.main()
