"""Verify the native route presentation without opening a Tk window."""

import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import Mock

from native_route_demo import NativeRouteWindow, planned_suffix, state_note
from replay_demo import CYAN


class NativeRouteDemoTests(unittest.TestCase):
    def app(self, *, mode="detour", status="moving", target: int | None = 2):
        sample = {
            "vehicles": [
                {
                    "slot": 60,
                    "kind": "car",
                    "x": 180,
                    "y": 12,
                    "length": 14,
                    "target": target,
                    "lanes": [1, 2],
                    "stopped": status == "waiting",
                }
            ],
            "history": ["us101", "junction"],
            "status": status,
            "route": "none" if status == "unserved" else "surface",
            "closed": 2 if mode == "isolated" else 1,
            "gate_open": False,
            "city_tick": 33,
            "informed": True,
        }
        payload = {
            "decision": 168,
            "completed": 0,
            "queued": 1,
            "unfinished": 2,
            "unserved": int(status == "unserved"),
        }
        app = NativeRouteWindow.__new__(NativeRouteWindow)
        app.scale = 1
        app.view = Mock()
        app.buttons = []
        app.title = "Rust routes"
        app.proof = None
        app.study = SimpleNamespace(
            mode=mode,
            timing={
                "first_report": 29,
                "early": {"informed": 29, "decision": 156},
                "late": {"informed": 33, "decision": 168},
            },
            plans={
                168: None
                if status == "unserved"
                else ["us101", "junction", "surface", "receiver"]
            },
            late=True,
            holds={"decision": 168},
            sample=lambda _: sample,
            payload=lambda _: payload,
            result={"passed": True, "matched": 600, "total": 600},
        )
        app.p = SimpleNamespace(
            step=168, end=600, running=False, complete=False, speed=2
        )
        return app, sample

    def test_full_map_and_controls_and_evidence_are_visible(self):
        app, _ = self.app()
        app.draw()
        texts = [
            call.kwargs["text"]
            for call in cast(Mock, app.view).create_text.call_args_list
        ]
        for label in (
            "Original",
            "Close turn",
            "Close both",
            "Early 28",
            "Late 32",
            "L_E1 →",
            "L_E2 →",
            "Freeway",
            "Surface detour",
            "Exit",
            "Check replay",
            "Identical committed records",
            "Decision step 168",
            "us101 → junction",
            "surface → receiver",
        ):
            self.assertIn(label, texts)
        reservations = [
            c
            for c in cast(Mock, app.view).create_rectangle.call_args_list
            if c.kwargs.get("outline") == CYAN
        ]
        self.assertEqual(len(reservations), 2)

    def test_unserved_and_waiting_are_distinct(self):
        _, waiting = self.app(status="waiting", target=None)
        self.assertIn("Waiting at the gate", state_note(waiting))
        self.assertNotIn("Both routes", state_note(waiting))
        _, unserved = self.app(mode="isolated", status="unserved", target=None)
        self.assertIn("unserved", state_note(unserved))
        self.assertEqual(planned_suffix(unserved, None), "No legal continuation")

    def test_timing_on_original_selects_a_closure_case(self):
        app, _ = self.app(mode="original")
        app.select = Mock()
        app.timing(False)
        app.select.assert_called_once_with("detour", False)

    def test_terminal_prefix_has_no_remaining_roads(self):
        _, sample = self.app()
        sample["history"] = ["us101", "junction", "surface", "receiver"]
        self.assertEqual(planned_suffix(sample, sample["history"]), "On the final road")
        sample["status"] = "completed"
        self.assertEqual(planned_suffix(sample, sample["history"]), "Trip complete")


if __name__ == "__main__":
    unittest.main()
