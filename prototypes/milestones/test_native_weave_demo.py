"""Render real Python-shaped samples without opening a desktop window."""

import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

from choice_flow import PythonLookup
from native_weave_demo import NativeWeaveWindow
from passing_study import Pair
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
            holds={"final": source.end},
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

    def test_both_cases_draw_at_every_step_without_a_window(self):
        for case in ("pass", "weave"):
            window = self.window(case)
            for step in range(window.study.end + 1):
                window.p.step = step
                window.p.current = window.study.sample(step)
                cast(Mock, window.view).reset_mock()
                window.draw()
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
