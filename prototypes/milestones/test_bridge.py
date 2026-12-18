"""Guided controller regressions without a Tk window or display server."""

import unittest
from collections import Counter
from unittest.mock import patch

from bridge import BridgeMap
from motion import STEPS
from traffic import RUN_LENGTH, SECOND_NS


class RecordingCanvas:
    def __init__(self):
        self.lines = []

    def delete(self, tag):
        self.lines.clear()

    def create_line(self, *coords, **options):
        self.lines.append(coords)

    def create_oval(self, *coords, **options):
        pass

    def after(self, delay, callback):
        pass


class HeadlessBridge(BridgeMap):
    def __init__(self, demo=True):
        self.demo = demo
        self.scale = 1
        self.view = RecordingCanvas()
        self.reset()

    def draw(self):
        self.vehicles()


def advance(window, elapsed=SECOND_NS):
    with patch("bridge.time.monotonic_ns", return_value=window.last + elapsed):
        window.frame()


def run_to(window, tick):
    for _ in range(tick - window.city.tick):
        advance(window)


class GuidedBridgeTests(unittest.TestCase):
    def start(self, route="surface", ramp=True):
        window = HeadlessBridge()
        window.act(route)
        if ramp:
            window.act("ramp")
        window.act(" ")
        return window

    def test_build_before_explicit_start_and_normal_autostart(self):
        for route in ("surface", "freeway"):
            window = HeadlessBridge()
            self.assertEqual(window.city.route, "none")
            self.assertIn("Choose", window.demo_prompt())
            window.act(" ")
            window.act(route)
            window.act("ramp")
            for key in ("1", "2", "3"):
                window.act(key)
                advance(window)
                self.assertEqual(window.city.tick, 0)
                self.assertTrue(window.clock.paused)
            self.assertIn("Press Space to start.", window.demo_prompt())
            window.act(" ")
            advance(window)
            self.assertEqual(window.city.tick, 1)
        normal = HeadlessBridge(demo=False)
        normal.act("surface")
        self.assertFalse(normal.clock.paused)

    def test_tick_40_final_sample_stays_visible_until_next_tick(self):
        window = self.start()
        run_to(window, 39)
        self.assertFalse(window.clock.paused)
        advance(window)
        self.assertEqual(window.city.tick, 40)
        self.assertTrue(window.clock.paused)
        self.assertTrue(window.final_sample)
        final = window.flow.frames[-1]
        self.assertIs(window.sample, final)
        counts = window.crossed + Counter(t.kind for t in final.departures)
        lines = list(window.view.lines)
        for action in ("3", "1", "2", "freeway"):
            window.act(action)
            advance(window)
            window.show_sample()
            self.assertEqual(window.city.tick, 40)
            self.assertTrue(window.clock.paused)
            self.assertIs(window.sample, final)
            self.assertEqual(window.view.lines, lines)
            self.assertEqual(
                window.crossed + Counter(t.kind for t in window.sample.departures),
                counts,
            )
        self.assertIn("Still paused", window.demo_prompt())
        window.act(" ")
        advance(window, SECOND_NS // 8)
        self.assertIs(window.sample, final)
        self.assertEqual(window.view.lines, lines)
        for key in ("3", "1", "2"):
            window.act(key)
            window.show_sample()
            self.assertIs(window.sample, final)
            self.assertEqual(window.view.lines, lines)
        # Finish the interval at 2x: tick 41 starts at tick 40's final positions.
        advance(window, SECOND_NS * 3 // 8)
        self.assertEqual(window.city.tick, 41)
        self.assertIs(window.sample, window.flow.frames[0])
        self.assertEqual(window.view.lines, lines)
        self.assertEqual(window.crossed, counts)
        run_to(window, RUN_LENGTH)
        self.assertEqual(window.city.tick, RUN_LENGTH)
        self.assertTrue(window.clock.paused)
        self.assertIs(window.sample, window.flow.frames[-1])

    def test_hold_only_for_surface_with_both_approaches(self):
        for route, ramp in (("freeway", True), ("surface", False)):
            window = self.start(route, ramp)
            run_to(window, RUN_LENGTH)
            self.assertEqual(window.city.tick, RUN_LENGTH)
            self.assertFalse(window.final_sample)
            self.assertTrue(window.clock.paused)

    def test_queue_peaks_include_skipped_substeps_and_never_fall(self):
        histories = []
        saw_instantaneous_dip = False
        for indices in (range(STEPS), (0, STEPS // 2, STEPS - 1)):
            window = self.start()
            previous_peak = 0
            expected_history = []
            for tick in range(1, RUN_LENGTH + 1):
                window.clock.progress_ns = 0
                window.step()
                frames = window.flow.frames
                for index in indices:
                    window.clock.progress_ns = (index * SECOND_NS + STEPS - 1) // STEPS
                    window.show_sample()
                    displayed = (
                        STEPS if window.final_sample or tick == RUN_LENGTH else index
                    )
                    self.assertEqual(
                        window.queue_peak,
                        max(sample.queued for sample in frames[: displayed + 1]),
                    )
                    saw_instantaneous_dip |= window.sample.queued < window.queue_peak
                    peak = max(window.history + [window.queue_peak])
                    self.assertGreaterEqual(peak, previous_peak)
                    previous_peak = peak
                expected_history.append(max(sample.queued for sample in frames))
                self.assertEqual(window.history, expected_history[:-1])
                if tick == 40:
                    window.act("freeway")
                    window.act(" ")
            histories.append(window.history + [window.queue_peak])
            self.assertEqual(histories[-1], expected_history)
        self.assertEqual(histories[0], histories[1])
        self.assertTrue(saw_instantaneous_dip)

    def test_restart_resets_demo_and_all_run_state(self):
        window = self.start()
        run_to(window, 40)
        window.act("freeway")
        window.act("3")
        window.act("restart")
        self.assertTrue(window.demo)
        self.assertEqual(window.city.tick, 0)
        self.assertEqual(window.city.route, "none")
        self.assertFalse(window.city.ramp)
        self.assertEqual(window.built, set())
        self.assertEqual(window.earned, set())
        self.assertEqual(window.history, [])
        self.assertEqual(window.queue_peak, 0)
        self.assertEqual(window.crossed, Counter())
        self.assertEqual(window.sample.bodies, {})
        self.assertEqual(window.flow.frames, [])
        self.assertTrue(window.clock.paused)
        self.assertEqual(window.clock.speed, 1)
        self.assertEqual(window.clock.progress_ns, 0)
        self.assertIsNone(window.rate)
        self.assertIsNone(window.focus)
        self.assertFalse(window.final_sample)
        window.act("freeway")
        window.act("ramp")
        window.act(" ")
        run_to(window, RUN_LENGTH)
        self.assertEqual(window.city.tick, RUN_LENGTH)
        self.assertFalse(window.final_sample)


if __name__ == "__main__":
    unittest.main()
