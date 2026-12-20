"""Exercise two-way presentation without creating a native window."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from comparison_window import GOLD, WASH
from replay_demo import INK, MINT, NAVY, PAPER
from report_canvas import SLATE, SOFT, TEAL
from twoway_demo import STOPS, TwoWayWindow, held_lanes, message, proof_detail, station


class ProofTests(unittest.TestCase):
    def test_malformed_record_has_no_trusted_simulation_step(self):
        self.assertEqual(
            proof_detail({"first": {"record": 7}}), "First difference at record 7"
        )
        self.assertEqual(
            proof_detail({"first": {"tick": 0, "record": 1}}),
            "First difference at step 0",
        )
        self.assertEqual(
            proof_detail({"passed": False, "unavailable": True}),
            "Recording unavailable",
        )


class TwoWayDemoTests(unittest.TestCase):
    def test_text_palette_meets_seven_to_one_contrast(self):
        def luminance(color):
            channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
            linear = [
                n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4
                for n in channels
            ]
            return sum(
                n * weight
                for n, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
            )

        for foreground, background in (
            (INK, PAPER),
            (INK, WASH),
            (INK, SOFT),
            (SLATE, PAPER),
            (SLATE, WASH),
            (PAPER, NAVY),
            (PAPER, SLATE),
            (PAPER, TEAL),
            (MINT, NAVY),
            (GOLD, NAVY),
            (NAVY, MINT),
        ):
            light, dark = sorted(
                (luminance(foreground), luminance(background)), reverse=True
            )
            with self.subTest(foreground=foreground, background=background):
                self.assertGreaterEqual((light + 0.05) / (dark + 0.05), 7)

    def test_overview_west_group_is_above_east_without_mirroring(self):
        app = TwoWayWindow.__new__(TwoWayWindow)
        app.text = Mock()
        app.box = Mock()
        app.attachments = ()
        app.p = SimpleNamespace(direction="west")
        app.overview({"west_open": False, "vehicles": []}, {"slot": 101})
        headings = {
            call.args[2]: call.args[1]
            for call in app.text.call_args_list
            if call.args[2] in ("WEST ← San Francisco", "EAST → Oakland")
        }
        self.assertLess(headings["WEST ← San Francisco"], headings["EAST → Oakland"])
        self.assertLess(station(0), station(1500))

    def test_follow_pauses_at_same_step_without_restarting(self):
        app = TwoWayWindow.__new__(TwoWayWindow)
        app.cancel = Mock()
        app.draw = Mock()
        app.p = SimpleNamespace(follow=Mock(), step=37)
        app.follow("east")
        app.cancel.assert_called_once()
        app.p.follow.assert_called_once_with("east")
        self.assertEqual(app.p.step, 37)
        app.draw.assert_called_once()

    def test_reservations_and_projection_preserve_direction_independent_geometry(self):
        self.assertEqual(held_lanes((1 << 3) | (1 << 4)), [3, 4])
        self.assertLess(station(0), station(380))
        self.assertLess(station(380), station(1280))
        self.assertLess(station(1280), station(1500))

    def test_draw_all_stops_both_selections_without_native_ui(self):
        for direction in ("west", "east"):
            for phase in [key for key, _ in STOPS] + ["motion"]:
                with self.subTest(direction=direction, phase=phase):
                    slot = 101 if direction == "west" else 1
                    payload = {
                        "phase": phase,
                        "direction": direction,
                        "slot": slot,
                        "segment": "completed" if phase == "final" else "deck",
                        "held": (1 << 3) | (1 << 4),
                        "east_queued": 0,
                        "west_queued": 3,
                        "east_completed": 4,
                        "west_completed": 1,
                        "requested": 12,
                        "completed": 5,
                        "unfinished": 7,
                    }
                    sample = {
                        "west_open": phase in ("release", "final"),
                        "vehicles": []
                        if phase == "final"
                        else [
                            {
                                "direction": d,
                                "slot": s,
                                "station": 750,
                                "y": 60,
                                "length": 24,
                            }
                            for d, s in (("east", 1), ("west", 101))
                        ],
                    }
                    app = TwoWayWindow.__new__(TwoWayWindow)
                    app.scale = 1
                    app.view = Mock()
                    app.buttons = []
                    app.title = "Two-way"
                    app.proof = None
                    app.study = SimpleNamespace(
                        holds={key: i * 10 for i, (key, _) in enumerate(STOPS)},
                        sample=lambda _, s=sample: s,
                        payload=lambda _, _d, p=payload: p,
                        setup=lambda: {
                            "layout": {
                                "attachments": [
                                    {
                                        "direction": d,
                                        "shore": shore,
                                        "station": 380 if shore == "sf" else 1280,
                                        "lane": 3,
                                        "ramp": 1,
                                        "role": "entry",
                                    }
                                    for d in ("east", "west")
                                    for shore in ("sf", "oakland")
                                ]
                            }
                        },
                        result={"passed": True, "matched": 20, "total": 20},
                    )
                    app.p = SimpleNamespace(
                        direction=direction,
                        step=0,
                        end=100,
                        running=False,
                        complete=False,
                        speed=2,
                    )
                    app.attachments = app.study.setup()["layout"]["attachments"]
                    app.draw()
                    texts = [
                        call.kwargs["text"]
                        for call in app.view.create_text.call_args_list
                    ]
                    self.assertIn("West truck", texts)
                    self.assertIn("East truck", texts)
                    self.assertIn(f"Gold · {direction} truck #{slot}", texts)
                    for _, label in STOPS:
                        self.assertIn(label, texts)
                    for lane in range(1, 6):
                        for side in ("west", "east"):
                            self.assertEqual(
                                texts.count(f"L_{side[0].upper()}{lane}"),
                                2 if side == direction else 1,
                            )
                    for label in (
                        "East completed",
                        "West completed",
                        "East queued now",
                        "West queued now",
                        "Replay evidence",
                    ):
                        self.assertIn(label, texts)
                    self.assertTrue(all(message(payload)))


if __name__ == "__main__":
    unittest.main()
