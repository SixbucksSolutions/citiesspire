"""Exercise route-failure and finite-wait presentation without opening Tk."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from diversion_demo import DiversionWindow, message


class DiversionDemoTests(unittest.TestCase):
    def test_no_route_and_capacity_wait_have_distinct_explanations(self):
        no_route = message({"phase": "fork", "route": "none", "closed": 2})
        wait = message({"phase": "waiting", "route": "surface", "closed": 1})
        self.assertIn("No connected turn", no_route[0])
        self.assertIn("Unserved", no_route[1])
        self.assertIn("real wait", wait[0])
        self.assertIn("finite lane", wait[1])

    def test_draw_handles_live_and_terminal_states_without_a_window(self):
        for mode, route, closed, phase, status in (
            ("original", "freeway", 0, "waiting", "waiting"),
            ("detour", "surface", 1, "release", "moving"),
            ("isolated", "none", 2, "final", "unserved"),
        ):
            with self.subTest(mode=mode):
                sample = {
                    "vehicles": []
                    if phase == "final"
                    else [{"slot": 60, "kind": "car", "x": 300, "y": 12, "length": 14}],
                    "history": ["us101", "junction"],
                    "status": status,
                    "route": route,
                    "closed": closed,
                    "gate_open": phase != "waiting",
                }
                payload = {
                    "mode": mode,
                    "route": route,
                    "closed": closed,
                    "phase": phase,
                    "completed": 1,
                    "queued": int(phase == "waiting"),
                    "unfinished": int(phase != "final"),
                    "unserved": int(phase == "final"),
                }
                app = DiversionWindow.__new__(DiversionWindow)
                app.scale = 1
                app.view = Mock()
                app.buttons = []
                app.title = "Diversion"
                app.proof = None
                app.study = SimpleNamespace(
                    mode=mode,
                    holds={},
                    sample=lambda _, s=sample: s,
                    payload=lambda _, p=payload: p,
                    result={"passed": True, "matched": 1, "total": 1},
                )
                app.p = SimpleNamespace(
                    step=10, end=20, running=False, complete=False, speed=2
                )
                app.draw()
                text = [
                    call.kwargs["text"] for call in app.view.create_text.call_args_list
                ]
                self.assertIn("us101  →  junction", text)
                for label in ("Completed", "Queued now", "Unfinished", "Unserved"):
                    self.assertIn(label, text)
                self.assertIn(f"Status  {status}     /     Route  {route}", text)


if __name__ == "__main__":
    unittest.main()
