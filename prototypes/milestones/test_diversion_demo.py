"""Exercise route-failure and finite-wait presentation without opening Tk."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from diversion_demo import DiversionWindow, message
from route_view import ribbon, route_pitch, route_y


class DiversionDemoTests(unittest.TestCase):
    def test_branch_separates_only_after_fork_and_converges_at_receiver(self):
        for pitch in (18, 50, 55):
            self.assertEqual(route_pitch(180, pitch), pitch)
            self.assertEqual(route_pitch(230, pitch), pitch)
            self.assertGreater(route_pitch(290, pitch), pitch + 40)
            self.assertEqual(route_pitch(350, pitch), pitch + 45)
            self.assertGreater(route_pitch(420, pitch), 0)
            self.assertEqual(route_pitch(500, pitch), 0)
            self.assertEqual(route_y(500, 24, 324, pitch), 324)
            self.assertEqual(
                route_y(290, 12, 324, pitch),
                (route_y(290, 0, 324, pitch) + route_y(290, 24, 324, pitch)) / 2,
            )

    def test_ribbon_tracks_front_and_rear_across_geometry_break(self):
        app = SimpleNamespace(view=Mock(), px=lambda x: x)
        ribbon(app, lambda x: x, 220, 280, 24, 324, 50, 14, "gold")
        coords = app.view.create_polygon.call_args.args
        self.assertEqual(coords[:2], (220, route_y(220, 24, 324, 50) - 14))
        self.assertIn(230, coords)
        self.assertIn(route_y(265, 24, 324, 50) - 14, coords)
        self.assertEqual(coords[-2:], (220, route_y(220, 24, 324, 50) + 14))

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
