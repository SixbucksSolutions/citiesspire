"""Local trace integrity for the paired driving lab. No UI or chat delivery."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from driving_playback import Playback
from driving_study import compare
from playtest_events import PlaytestReader


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def player(self, case="merge", session=None):
        player = Playback(compare(case, repeats=2), session, self.directory)
        assert isinstance(player.session, str)
        self.addCleanup(player.finish, "window_close")
        return player

    def test_pause_rewind_restart_and_single_trace_per_run(self):
        p = self.player()
        assert isinstance(p.session, str)
        reader = PlaytestReader(self.directory, p.session)
        self.assertEqual(reader.poll(), [])
        p.toggle()
        p.advance(99)
        self.assertFalse(p.running)
        self.assertEqual(p.step, 1)
        [notice] = reader.poll()
        self.assertIn("paused tick=0", notice)
        self.assertIn("left_stopped_slide=6", notice)
        self.assertIn("right_stopped_slide=0", notice)
        p.follow(1)
        p.advance(99)
        [notice] = reader.poll()
        self.assertIn("driving_focus=1", notice)
        p.seek(2)
        [notice] = reader.poll()
        self.assertIn("driving_step=2 ", notice)
        p.seek(10**6)
        self.assertTrue(p.complete)
        [notice] = reader.poll()
        self.assertIn("complete", notice)
        self.assertIn("driving_matched=1", notice)
        old = p.trace
        p.seek(p.step - 1)
        self.assertNotEqual(p.trace.run_id, old.run_id)
        self.assertEqual(old.session_id, p.session)
        self.assertFalse(p.complete)
        p.finish("window_close")
        [notice] = reader.poll()
        self.assertIn("closed", notice)
        assert old.path is not None
        rows = [json.loads(line) for line in old.path.read_text().splitlines()]
        frames = [r for r in rows if r["event"] == "driving_frame"]
        self.assertEqual(
            [r["driving"]["step"] for r in frames],
            list(range(1, p.comparison.steps + 1)),
        )
        self.assertEqual(rows[-1]["event"], "run_end")
        self.assertEqual(rows[-1]["left"], p.comparison.left.frames[-1])

    def test_finish_from_start_has_all_samples_and_no_early_results(self):
        p = self.player("exit")
        assert isinstance(p.session, str)
        reader = PlaytestReader(self.directory, p.session)
        self.assertEqual(reader.poll(), [])
        p.seek(p.comparison.steps)
        [notice] = reader.poll()
        self.assertIn("complete tick=90", notice)
        self.assertIn("right_successful=28", notice)
        self.assertIn("driving_case=exit", notice)
        self.assertEqual(reader.poll(), [])
        assert p.trace.path is not None
        with p.trace.path.open() as stream:
            request = {
                trip["slot"]: trip for trip in json.loads(next(stream))["demand"]
            }
            for step in range(1, p.comparison.steps + 1):
                row = json.loads(next(stream))
                for key, arm in (
                    ("left", p.comparison.left),
                    ("right", p.comparison.right),
                ):
                    self.assertEqual(row[key]["step"], step)
                    for v in row[key]["vehicles"]:
                        identity = request[v["slot"]]
                        v.update(id=identity["id"], kind=identity["kind"])
                    self.assertEqual(row[key], arm.frames[step])
            self.assertEqual(json.loads(next(stream))["reason"], "complete")

    def test_late_turn_after_switching_case(self):
        p = self.player("brake")
        assert isinstance(p.session, str)
        reader = PlaytestReader(self.directory, p.session)
        p.advance(30)
        [notice] = reader.poll()
        self.assertIn("left_stopped_slide=8.25", notice)
        p.finish("restart")
        [restart] = reader.poll()
        self.assertIn("restarted", restart)
        q = self.player("turn", p.session)
        q.advance(q.comparison.steps)
        [decision] = reader.poll()
        self.assertIn("left_missed=1", decision)
        self.assertIn("right_missed=0", decision)
        self.assertIn(q.trace.run_id, decision)

    def test_only_sanitized_checkpoint_fields(self):
        p = self.player()
        assert isinstance(p.session, str)
        reader = PlaytestReader(self.directory, p.session)
        p.trace.emit(
            "action",
            1,
            control="pause",
            driving={
                "case": "brake",
                "step": 2,
                "matched": "private",
                "left": {
                    "owner": "untrusted",
                    "waiting": -1,
                    "peak": True,
                    "queued": 2,
                },
                "right": [],
            },
        )
        [notice] = reader.poll()
        self.assertTrue(
            notice.endswith("driving_case=brake driving_step=2 left_queued=2")
        )
        p.trace.emit(
            "action", 2, control="pause", driving={"case": "untrusted", "step": 3}
        )
        [notice] = reader.poll()
        self.assertNotIn("untrusted", notice)


if __name__ == "__main__":
    unittest.main()
