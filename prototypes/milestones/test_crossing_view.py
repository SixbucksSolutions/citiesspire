"""Headless checks of crossing sample rendering and population accounting."""

import tkinter as tk
import unittest
from typing import cast

from crossing_view import CrossingView, population_counts


class Canvas:
    def __init__(self):
        self.items = []

    def delete(self, _tag):
        self.items.clear()

    def __getattr__(self, name):
        if name.startswith("create_"):
            return lambda *args, **kwargs: self.items.append((name, args, kwargs))
        raise AttributeError(name)


class CrossingViewTests(unittest.TestCase):
    def view(self, scale: float = 1):
        view = CrossingView.__new__(CrossingView)
        view.canvas = cast(tk.Canvas, Canvas())
        view.scale = scale
        return view

    def test_populations_distinguish_waiting_and_stopped_after(self):
        vehicles = [
            {"route": "bay", "direction": "out", "stage": "waiting", "stopped": True},
            {"route": "bay", "direction": "out", "stage": "bridge", "stopped": True},
            {
                "route": "bay",
                "direction": "out",
                "stage": "downstream",
                "stopped": True,
            },
            {
                "route": "bay",
                "direction": "out",
                "stage": "downstream",
                "stopped": False,
            },
            {"route": None, "direction": "out", "stage": "approach", "stopped": True},
        ]
        counts = population_counts(vehicles)
        self.assertEqual(counts["bay", "out", "queued"], 1)
        self.assertEqual(counts["bay", "out", "after"], 1)
        self.assertEqual(sum(counts.values()), 2)

    def test_bridge_progress_has_correct_direction(self):
        for direction, expected in (("out", 345), ("in", 535)):
            view = self.view()
            view._vehicle(
                {"direction": direction, "lane": 1, "progress": 0.25, "kind": "car"},
                163,
                2,
                False,
            )
            body = cast(Canvas, view.canvas).items[1]
            self.assertEqual((body[1][0] + body[1][2]) / 2, expected)
            self.assertEqual((body[1][1] + body[1][3]) / 2 > 163, direction == "out")

    def test_all_cases_render_at_supported_scales(self):
        for scale in (0.72, 1):
            for case in ("base", "wide", "gate"):
                view = self.view(scale)
                view.draw(case, {"vehicles": []})
                text = [item[2].get("text") for item in cast(Canvas, view.canvas).items]
                self.assertEqual("UNBUILT · no connection" in text, case != "gate")
                self.assertIn("BAY BRIDGE", text)
                self.assertIn("GOLDEN GATE", text)


if __name__ == "__main__":
    unittest.main()
