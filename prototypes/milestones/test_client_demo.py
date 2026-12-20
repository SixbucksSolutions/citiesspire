"""Check replay-lab rendering and controls without creating native windows."""

import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

from client_demo import STOPS, ClientWindow, proof_detail


class ClientDemoTests(unittest.TestCase):
    def app(self) -> Any:
        app = ClientWindow.__new__(ClientWindow)
        app.scale = 1
        app.view = Mock()
        app.buttons = []
        app.title = "Replay lab"
        app.proof = None
        app.fault = None
        app.cancel = Mock()
        app.p = SimpleNamespace(
            step=10,
            end=100,
            running=False,
            complete=False,
            camera="overview",
            speed=2,
            move_camera=Mock(),
            verified=Mock(),
        )
        scene = {
            "case": "bridge",
            "local_step": 2,
            "length": 1500,
            "focus_slot": 101,
            "focus_id": "vehicle_mock",
            "lanes": 5,
            "completed": 2,
            "queued": 3,
            "unserved": 1,
            "gate": 240,
            "vehicles": [
                {
                    "slot": 101,
                    "station": 750,
                    "length": 24,
                    "direction": "west",
                    "y": 48,
                }
            ],
        }
        costs = {
            "simulation": 5,
            "samples": 20,
            "projection": 9,
            "encoding": 3,
            "total": 37,
        }
        app.study = SimpleNamespace(
            holds={k: i * 10 for i, (k, _) in enumerate(STOPS)},
            scene=lambda _: scene,
            repeats=3,
            costs={"python": costs, "rust": costs},
            result={"passed": True, "matched": 100, "total": 100, "ids": 9},
        )
        return app

    def test_both_cameras_render_stops_direction_labels_and_evidence(self):
        app = self.app()
        for camera in ("overview", "follow"):
            app.p.camera = camera
            app.view.reset_mock()
            app.draw()
            labels = [c.kwargs["text"] for c in app.view.create_text.call_args_list]
            for label in [
                *(label for _, label in STOPS),
                "Overview",
                "Follow",
                "Inject fault",
                "Restore",
                "L_W1",
                "L_E1",
                "REPLAY EVIDENCE",
            ]:
                self.assertIn(label, labels)
            self.assertTrue(any("stable vehicle IDs" in label for label in labels))
            self.assertNotIn("D3", labels)

    def test_west_group_is_above_east_without_renumbering(self):
        app = self.app()
        app.draw()
        labels = {
            c.kwargs["text"]: c.args[1] for c in app.view.create_text.call_args_list
        }
        self.assertLess(labels["L_W1"], labels["L_E1"])
        self.assertLess(labels["L_W1"], labels["L_W5"])
        self.assertLess(labels["L_E1"], labels["L_E5"])

    def test_each_case_draws_with_both_cameras(self):
        app = self.app()
        for case in ("merge", "pass", "detour", "isolated", "bridge"):
            for camera in ("overview", "follow"):
                app.p.camera = camera
                scene = {
                    "case": case,
                    "local_step": 1,
                    "length": 600,
                    "focus_slot": 1,
                    "focus_id": "vehicle_mock",
                    "lanes": 3,
                    "completed": 0,
                    "queued": 2,
                    "unserved": 1,
                    "closed": 2,
                    "gate": 560,
                    "vehicles": [],
                }
                app.study.scene = lambda _, s=scene: s
                app.draw()

    def test_camera_preserves_step_and_cancels_timer(self):
        app = self.app()
        app.draw = Mock()
        app.camera("follow")
        app.cancel.assert_called_once()
        app.p.move_camera.assert_called_once_with("follow")
        self.assertEqual(app.p.step, 10)

    def test_fault_published_separately_and_restore_rechecks_recording(self):
        app = self.app()
        app.draw = Mock()
        proof = {
            "passed": False,
            "detected": True,
            "first": {"tick": 10, "step": 2, "case": "bridge", "field": "state.id"},
        }
        app.study.inject = Mock(return_value=proof)
        app.inject()
        self.assertIsNone(app.proof)
        self.assertEqual(app.fault, proof)
        app.p.verified.assert_called_once_with(proof)
        app.check = Mock()
        app.restore()
        self.assertIsNone(app.fault)
        app.check.assert_called_once()

    def test_injection_failure_is_visible_and_stops_playback(self):
        app = self.app()
        app.draw = Mock()
        app.study.inject = Mock(side_effect=OSError)
        app.inject()
        self.assertFalse(app.p.running)
        self.assertTrue(app.fault["unavailable"])
        app.p.verified.assert_not_called()

    def test_first_mismatch_preserves_global_and_local_positions(self):
        self.assertEqual(
            proof_detail({"first": {"tick": 100, "step": 2, "case": "bridge"}}),
            "Tick 100 · bridge · local step 2",
        )
        self.assertEqual(
            proof_detail({"first": {"record": 7}}), "First difference at record 7"
        )


if __name__ == "__main__":
    unittest.main()
