"""Check the paired drives, replay controls and local telemetry without a GUI."""

import json
import math
import unittest
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import junction as j
from junction_study import Playback, comparison
from playtest_events import PlaytestReader


class JunctionPlaybackTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = folder.name

    def playback(self, blocked=True, session=None):
        player = Playback(42, blocked, session, self.directory)
        self.addCleanup(player.finish, "window_close")
        return player

    def test_every_vehicle_keeps_its_space_including_the_arc_and_lane_change(self):
        for blocked in (True, False):
            for i, pair in enumerate(comparison(42, blocked)):
                for frame in (pair.early, pair.late):
                    self.assertEqual(
                        (frame["tick"], frame["substep"]), divmod(i, j.STEPS)
                    )
                    self.assertEqual(
                        frame["blocked"], blocked and i < j.RELEASE_TICK * j.STEPS
                    )
                    # Circles enclosing each vehicle body also cover angled turns.
                    for a, b in combinations(frame["vehicles"], 2):
                        clearance = sum(
                            math.hypot(j.PROFILES[v["kind"]].length / 2, 4)
                            for v in (a, b)
                        )
                        self.assertGreater(
                            math.hypot(a["x"] - b["x"], a["y"] - b["y"]), clearance
                        )

    def test_guides_step_and_skip_have_identical_outcomes(self):
        for blocked in (True, False):
            guided = self.playback(blocked)
            reader = PlaytestReader(Path(self.directory), guided.trace.session_id)
            self.assertEqual(reader.poll(), [])
            for i, hold in enumerate(guided.holds):
                guided.toggle()
                while guided.running:
                    guided.advance(j.STEPS)
                self.assertEqual(guided.step, hold)
                self.assertFalse(guided.complete)
                self.assertEqual(guided.pair.early["blocked"], blocked and i == 0)
                [message] = reader.poll()
                self.assertIn(" paused ", message)
                self.assertIn("junction_late_missed=1", message)
                self.assertIn("junction_early_missed=0", message)
                self.assertIn(f"junction_initial_blockage={int(blocked)}", message)
                self.assertNotIn(guided.pair.early["status"], message)
            guided.toggle()
            while guided.running:
                guided.advance(1)
            self.assertTrue(guided.complete)
            [final] = reader.poll()
            self.assertIn(f"complete tick={j.TICKS}", final)
            skipped = self.playback(blocked)
            skipped.advance()
            self.assertEqual(guided.pair, skipped.pair)
            assert skipped.trace.path is not None
            rows = [
                json.loads(line) for line in skipped.trace.path.read_text().splitlines()
            ]
            self.assertEqual(rows[0]["demand"], j.schedule(42))
            self.assertEqual(len(rows), j.TICKS * j.STEPS + 2)
            for pair, row in zip(skipped.frames, rows[:-1], strict=True):
                self.assertEqual(row["early"], pair.early)
                self.assertEqual(row["late"], pair.late)
            self.assertEqual(rows[-1]["reason"], "complete")
            self.assertEqual(rows[-1]["junction"], rows[-2]["junction"])

    def test_manual_pause_restart_and_bounded_feedback(self):
        first = self.playback()
        reader = PlaytestReader(Path(self.directory), first.trace.session_id)
        first.toggle()
        first.advance(1)
        [start] = reader.poll()
        self.assertIn("started tick=0 junction_substep=1", start)
        first.advance(j.STEPS)
        first.toggle()
        [pause] = reader.poll()
        self.assertIn("paused tick=1 junction_substep=1", pause)
        first.finish("restart")
        [restart] = reader.poll()
        self.assertIn("restarted tick=1", restart)
        second = self.playback(False, first.trace.session_id)
        self.assertNotEqual(first.trace.run_id, second.trace.run_id)
        second.trace.emit(
            "action",
            2,
            control="pause",
            junction={
                "early_x": "private note",
                "late_waiting": -1,
                "blocked": True,
                "substep": 0,
                "other": 17,
            },
        )
        [message] = reader.poll()
        self.assertTrue(message.endswith("paused tick=2 junction_substep=0"))
        second.advance()
        [message] = reader.poll()
        self.assertIn(f"run={second.trace.run_id} complete", message)
        self.assertEqual(reader.poll(), [])

    def test_only_a_played_window_reports_early_close(self):
        first = self.playback()
        reader = PlaytestReader(Path(self.directory), first.trace.session_id)
        first.finish("window_close")
        self.assertEqual(reader.poll(), [])
        second = self.playback(session=first.trace.session_id)
        second.advance(2)
        second.finish("window_close")
        [close] = reader.poll()
        self.assertIn("closed tick=0 junction_substep=2", close)
        self.assertEqual(reader.poll(), [])

    def test_reference_counters_are_measured_at_the_same_horizon(self):
        for blocked, early, late in (
            (True, (52.67, 5, 2, 0), (35, 6, 1, 1)),
            (False, (22.42, 6, 1, 0), (6.50, 6, 1, 1)),
        ):
            pair = comparison(42, blocked)[-1]
            for frame, expected in ((pair.early, early), (pair.late, late)):
                self.assertEqual(
                    (
                        round(frame["waiting"], 2),
                        frame["completed"],
                        frame["unfinished"],
                        frame["missed"],
                    ),
                    expected,
                )
                self.assertEqual(frame["tick"], j.TICKS)


if __name__ == "__main__":
    unittest.main()
