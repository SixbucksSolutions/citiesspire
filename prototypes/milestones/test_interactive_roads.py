"""Interactive road additions preserve turn policies and deterministic output."""

import unittest

from traffic import City
from turn import TurnGraph, Vehicle


def serial(work, items):
    return work(items)


def reversed_batches(work, items):
    return work(items[4:]) + work(items[:4])


class InteractiveRoadTests(unittest.TestCase):
    def test_no_automatic_edits(self):
        city = City(42, interactive=True)
        for _ in range(30):
            event = city.step(serial)
            self.assertEqual(event["arrivals"], [])
            self.assertEqual(event["awards"], [])
        self.assertEqual(city.route, "none")
        self.assertFalse(city.ramp)
        self.assertEqual(city.roads.links, ())
        self.assertFalse(city.build("ramp"))

    def test_additive_builds_and_duplicates(self):
        city = City(42, interactive=True)
        self.assertTrue(city.build("surface"))
        surface = set(city.roads.links)
        self.assertEqual(city.route, "surface")
        self.assertTrue(city.build("ramp"))
        self.assertTrue(city.ramp)
        self.assertTrue(city.roads.all_connected("road"))
        self.assertFalse(city.roads.all_connected("freeway"))
        self.assertTrue(city.build("freeway"))
        self.assertLessEqual(surface, set(city.roads.links))
        self.assertTrue(city.roads.all_connected("freeway"))
        self.assertEqual(city.route, "freeway")
        for stage in ("surface", "freeway", "ramp"):
            self.assertFalse(city.build(stage))
        self.assertEqual(len(city.roads.links), len(set(city.roads.links)))

    def test_direct_freeway_and_invalid_actions(self):
        city = City(42, interactive=True)
        self.assertTrue(city.build("freeway"))
        self.assertTrue(city.build("ramp"))
        self.assertTrue(city.roads.all_connected("freeway"))
        with self.assertRaises(ValueError):
            city.build("remove")
        with self.assertRaises(ValueError):
            City(42).build("surface")

    def test_capacity_policy_and_conservation(self):
        definition = TurnGraph.load().definition()
        definition["crossings"] = ["freight_first", "eligible"]
        city = City(42, TurnGraph(definition), interactive=True)
        city.build("surface")
        city.build("ramp")
        city.waiting = (
            Vehicle.seeded(42, 0, "us101", "car"),
            Vehicle.seeded(42, 1, "i280", "truck"),
            Vehicle.seeded(42, 2, "us101", "truck"),
        )
        event = city.step(serial)
        self.assertEqual([v["slot"] for v in event["crossings"]], [1])
        self.assertIn(Vehicle.seeded(42, 0, "us101", "car"), city.waiting)
        city.build("freeway")
        self.assertEqual(len(city.step(serial)["crossings"]), 2)

    def test_determinism_congestion_and_awards(self):
        cities = [City(42, interactive=True), City(42, interactive=True)]
        awards = []
        for tick in range(1, 61):
            for city in cities:
                if tick == 2:
                    city.build("surface")
                if tick == 3:
                    city.build("ramp")
                if tick == 31:
                    city.build("freeway")
            event = cities[0].step(serial)
            self.assertEqual(event, cities[1].step(reversed_batches))
            self.assertEqual(cities[0].waiting, cities[1].waiting)
            self.assertLessEqual(len(event["crossings"]), 1 if tick < 31 else 2)
            awards.extend(event["awards"])
            if tick == 30:
                self.assertGreater(len(cities[0].waiting), 0)
        self.assertCountEqual(
            awards, ["city.regional-connector", "city.full-throttle", "city.crossroads"]
        )


if __name__ == "__main__":
    unittest.main()
