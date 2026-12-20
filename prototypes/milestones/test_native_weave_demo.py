"""Render real Python-shaped samples without opening a desktop window."""

import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

from choice_flow import PythonLookup
from native_weave_demo import ROAD, NativeWeaveWindow
from passing_study import Pair
from replay_demo import CYAN
from weave_demo import SCALE, project
from weave_flow import FORK, LENGTH
from weave_study import Study as WeaveStudy


class NativeWeaveDemoTests(unittest.TestCase):
    def window(self, case):
        if case == "pass":
            source = Pair(42, True, PythonLookup)
            trips = {
                "baseline": source.base.trial.outcomes[0],
                "candidate": source.current.trial.outcomes[0],
            }
        else:
            source = WeaveStudy(42)
            trips = {key: trial.outcomes[0] for key, trial in source.trials.items()}
        study = SimpleNamespace(
            case=case,
            holds=source.holds
            if isinstance(source, WeaveStudy)
            else {"final": source.end},
            end=source.end,
            setup=source.setup,
            sample=source.sample,
            focus_id=next(iter(trips.values()))["id"],
            trips=trips,
            last_counts={key: {"completed": 5, "queued": 0} for key in trips},
            final=source.sample(source.end),
            result={"passed": True, "matched": source.end + 1, "total": source.end + 1},
            payload=lambda step: {"phase": "final" if step == source.end else "motion"},
        )
        window = NativeWeaveWindow.__new__(NativeWeaveWindow)
        window.view = Mock()
        window.scale = 1
        window.buttons = []
        window.title = "Rust weave"
        window.study = study
        window.proof = None
        window.p = SimpleNamespace(
            step=0,
            end=source.end,
            speed=2,
            running=False,
            complete=False,
            current=source.sample(0),
        )
        return window

    def test_exit_branches_then_levels_continuously(self):
        before = project(FORK - 1, 24)
        split = project(FORK, 24)
        after = project(FORK + 1, 24)
        self.assertAlmostEqual(split[0] - before[0], SCALE)
        self.assertAlmostEqual(after[0] - split[0], SCALE, places=4)
        self.assertEqual(before[1], split[1])
        self.assertGreater(after[1], split[1])
        self.assertEqual(project(LENGTH - 1, 24)[1], project(LENGTH, 24)[1])
        self.assertEqual(project(LENGTH, 0)[1], 0)
        self.assertAlmostEqual(project(LENGTH, 12)[1], project(LENGTH, 24)[1] / 2)

    def test_both_cases_draw_at_every_step_without_a_window(self):
        for case in ("pass", "weave"):
            window = self.window(case)
            weave_roads = None
            for step in range(window.study.end + 1):
                window.p.step = step
                window.p.current = window.study.sample(step)
                cast(Mock, window.view).reset_mock()
                window.draw()
                if case == "weave":
                    canvas = cast(Mock, window.view)
                    text = [c.kwargs["text"] for c in canvas.create_text.call_args_list]
                    self.assertEqual(text.count("0 – 650 map units →"), 2)
                    self.assertEqual(text.count("Fork"), 3)  # two markers and the tab
                    roads = [
                        c.args
                        for c in canvas.create_line.call_args_list
                        if c.kwargs["fill"] == ROAD
                    ]
                    if weave_roads is None:
                        self.assertEqual(len(roads), 6)
                        for branch in (roads[1], roads[4]):
                            self.assertGreater(branch[-1], branch[1] + 50)
                        weave_roads = roads
                    self.assertEqual(roads, weave_roads, step)
                for call in cast(Mock, window.view).create_text.call_args_list:
                    x, y = call.args
                    self.assertTrue(0 <= x <= 1320 and 0 <= y <= 874)
                    self.assertGreaterEqual(abs(call.kwargs["font"][1]), 12)
            labels = [
                call.kwargs["text"]
                for call in cast(Mock, window.view).create_text.call_args_list
            ]
            self.assertIn("Exact Rust vs Python", labels)
            self.assertIn("Saved-window replay", labels)
            finished = 5 if case == "pass" else 3
            self.assertEqual(labels.count(f"Finished {finished}    Queued 0"), 2)

    def test_cyan_reservation_key_matches_both_lanes_and_clears(self):
        self.assertEqual(CYAN, "#00ffff")
        for case, claim, release in (("pass", 306, 353), ("weave", 226, 273)):
            window = self.window(case)
            canvas = cast(Mock, window.view)
            for step, strokes in ((claim, 4), (release, 0)):
                canvas.reset_mock()
                window.p.step = step
                window.p.current = window.study.sample(step)
                window.draw()
                self.assertTrue(
                    any(
                        c.kwargs["text"].startswith("Cyan brackets")
                        for c in canvas.create_text.call_args_list
                    )
                )
                self.assertTrue(
                    any(
                        c.kwargs.get("fill") == CYAN
                        for c in canvas.create_rectangle.call_args_list
                    )
                )
                self.assertEqual(
                    sum(
                        c.kwargs["fill"] == CYAN
                        for c in canvas.create_line.call_args_list
                    ),
                    strokes,
                )

    def test_case_switch_clears_proof_and_delegates_recording_restart(self):
        window = self.window("pass")
        window.cancel = Mock()
        window.draw = Mock()
        window.p.select = Mock()
        window.proof = {"passed": True}
        window.select("weave")
        window.cancel.assert_called_once()
        window.p.select.assert_called_once_with("weave")
        self.assertIsNone(window.proof)
        window.draw.assert_called_once()


if __name__ == "__main__":
    unittest.main()
