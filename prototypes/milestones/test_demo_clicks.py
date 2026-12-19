"""Exercise native click dispatch without a display or a live chat."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import playtest_watch
from click_trace import MAX_CLICKS, ClickReader
from demo_clicks import install
from playtest_events import PlaytestReader
from street_catalog import PARCELS
from street_demo import StreetWindow
from street_playback import Playback
from street_study import Editor


class DemoClickTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        app = self.app = StreetWindow.__new__(StreetWindow)
        app.editor = Editor()
        app.p = Playback(app.editor.active, self.folder)
        self.addCleanup(app.p.finish, "window_close")
        app.preview_slot = app.p.slot
        app.scale = 1.5
        app.speed = 2
        app.parcel = None
        app.proof = None
        app.timer = None
        app.buttons = []
        app.root = Mock()
        app.view = Mock()
        app.view.find_overlapping.return_value = (15,)
        app.view.type.return_value = "text"
        app.view.winfo_width.return_value = 1980
        app.view.winfo_height.return_value = 1311
        app.view.bindtags.return_value = ("native",)
        app.view.winfo_children.return_value = []
        app.root.after_idle.side_effect = lambda fn: fn()
        app.draw = Mock()
        self.enabled = True
        install(app, app.p.trace, lambda: self.enabled)
        event_bindings = app.root.bind_class.call_args_list
        self.before = event_bindings[0].args[-1]
        self.after = event_bindings[1].args[-1]
        assert app.p.session is not None
        self.reader = ClickReader(self.folder, app.p.session)
        self.view = app.view

    def press(self, label, action, *, button=1):
        app = self.app
        app.buttons = [(4, 4, 104, 44, action)]
        self.view.itemcget.return_value = label
        event = SimpleNamespace(num=button, widget=app.view, serial=42, x=12, y=15)
        self.before(event)
        if button == 1:
            action()
        self.after(event)

    def test_preview_cancel_apply_and_after_complete(self):
        app = self.app
        app.seek(app.p.end)
        committed = app.p.trace
        assert committed.turn_path is not None
        previous = committed.turn_path.read_bytes()
        self.press("Four lanes", lambda: app.preview("wide", True))
        self.press("Cancel", app.cancel)
        self.press("Local trucks", lambda: app.preview("local", True))
        self.press("Apply plan", app.apply)
        self.press("Follow delivery", lambda: app.follow(local=True))
        self.press("Close bypass", lambda: app.preview("local", False))
        self.assertEqual(committed.turn_path.read_bytes(), previous)
        self.assertNotEqual(committed.run_id, app.p.trace.run_id)
        rows = [json.loads(line) for line in self.reader.path.read_bytes().splitlines()]
        self.assertEqual(
            [row["action"] for row in rows],
            ["wide", "cancel", "local", "apply", "delivery", "close_bypass"],
        )
        self.assertEqual([row["sequence"] for row in rows], list(range(6)))
        self.assertEqual(rows[0]["state"]["removed"], 8)
        self.assertEqual(rows[1]["state"]["plan"], "base")
        self.assertEqual(rows[3]["state"]["preview"], 0)
        self.assertEqual(rows[3]["run_id"], app.p.trace.run_id)
        self.assertEqual(rows[4]["state"]["slot"], 6)
        self.assertEqual(rows[5]["state"]["unserved"], 7)
        self.assertEqual((rows[0]["x"], rows[0]["y"]), (8, 10))
        self.assertEqual(len(self.reader.poll()), 2)

    def test_child_canvas_and_unrecognized_buttons_are_bounded(self):
        widget = Mock()
        widget.winfo_width.return_value = 1300
        widget.winfo_height.return_value = 650
        widget.winfo_toplevel.return_value = self.app.root
        event = SimpleNamespace(num=1, widget=widget, serial=3, x=252, y=207)
        self.before(event)
        self.app.select_parcel(PARCELS[0].id)
        self.after(event)
        self.press("DO NOT SEND CUSTOMER TEXT", lambda: None)
        self.press("Play", lambda: None, button=3)
        self.press("Cancel", lambda: None, button=2)
        (message,) = self.reader.poll()
        self.assertIn("action=parcel", message)
        self.assertIn("side=north", message)
        self.assertIn("parcel=1", message)
        self.assertIn("action=button", message)
        self.assertIn("button=2", message)
        self.assertIn("button=3", message)
        self.assertNotIn("CUSTOMER", message)

    def test_window_close_unbinds_both_tags_once(self):
        root = self.app.root
        destroy = root.bind.call_args.args[1]
        destroy(SimpleNamespace(widget=self.app.view))
        root.unbind_class.assert_not_called()
        destroy(SimpleNamespace(widget=root))
        self.assertEqual(
            [call.args for call in root.unbind_class.call_args_list],
            [call.args[:2] for call in root.bind_class.call_args_list],
        )
        root._root.assert_not_called()

    def test_disabled_or_retargeted_and_wheel_are_quiet(self):
        self.press("Play", lambda: None, button=4)
        self.press("Play", lambda: setattr(self, "enabled", False))
        self.press("Cancel", lambda: None)
        self.assertEqual(self.reader.poll(), [])

    def test_match_checkpoint_to_last_batch_only(self):
        run = f"session={self.app.p.session} run={self.app.p.trace.run_id}"
        other = "session=another run=different complete tick=3"
        first = run + " clicks #0 action=wide"
        second = run + " clicks #1 action=apply"
        pause = run + " paused tick=7"
        self.assertEqual(
            playtest_watch._combine([first, second, other, pause]),
            [first, second + "\n" + pause, other],
        )

    def test_close_drains_all_pending_clicks_once(self):
        session = self.app.p.session
        assert session is not None
        reader = PlaytestReader(self.folder, session)

        def close_window(_):
            for _i in range(MAX_CLICKS + 1):
                self.press("Cancel", lambda: None)
            return True

        with (
            patch.object(playtest_watch, "target", return_value="test"),
            patch.object(playtest_watch, "deliver", return_value="queued") as send,
        ):
            playtest_watch.follow(reader, "test", close_window, lambda _: None)
        emitted = " ".join(call.args[1] for call in send.call_args_list)
        self.assertEqual(emitted.count("action=cancel"), MAX_CLICKS + 1)
        self.assertIn(f"#{MAX_CLICKS} ", emitted)
        self.assertEqual(reader.poll(), [])

    def test_opt_out_does_not_install_any_input_handler(self):
        with (
            patch.object(playtest_watch, "target", return_value=None),
            patch("demo_clicks.install") as wire,
        ):
            stop = playtest_watch.start_for_window(self.app.p.trace, window=self.app)
            wire.assert_not_called()
            stop.set()
