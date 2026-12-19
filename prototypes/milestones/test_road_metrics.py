"""Road measurement regressions, independent of display and wall-clock speed."""

import unittest
from dataclasses import FrozenInstanceError

from corridor import PATHS
from motion import STEPS, Body, Sample, TrafficFlow
from road_metrics import TrafficStats
from traffic import City
from turn import Vehicle


def serial(work, items):
    return work(items)


def reversed_delivery(work, items):
    return list(reversed(work(items)))


def sample(*entries, outside=0, departures=()):
    return Sample(
        {body.trip.id: (road, body) for road, body in entries}, outside, departures
    )


class MetricsTests(unittest.TestCase):
    def test_counts_wait_speed_and_immutable_history(self):
        stats = TrafficStats(42)
        self.assertEqual(set(stats.current.roads), set(PATHS))
        self.assertTrue(all(r.speed is None for r in stats.current.roads.values()))
        first = Body(Vehicle.seeded(42, 0, "us101", "car"), 30, 0)
        second = Body(Vehicle.seeded(42, 1, "us101", "car"), 60, 10)
        frame = sample(("us101", first), ("us101", second), outside=2)
        readings = stats.record(1, [frame] * (STEPS + 1), [first.trip.id])
        self.assertEqual(len(readings), STEPS + 1)
        self.assertEqual(readings[0].wait, 0)
        road = readings[-1].roads["us101"]
        self.assertEqual(
            (road.onmap, road.stopped, road.speed, road.wait), (2, 1, 5, 1)
        )
        self.assertEqual((stats.current.wait, stats.current.offmap_wait), (3, 2))
        self.assertEqual(readings[1].roads["us101"].wait, 1 / STEPS)
        with self.assertRaises(TypeError):
            readings[0].roads["us101"] = road
        with self.assertRaises(FrozenInstanceError):
            road.wait = 100
        with self.assertRaises(FrozenInstanceError):
            readings[0].wait = 100
        stats.record(2, [frame] * (STEPS + 1), [])
        self.assertEqual(road.wait, 1)
        self.assertEqual(stats.current.wait, 6)
        with self.assertRaises(ValueError):
            stats.record(2, [frame] * (STEPS + 1), [])

    def test_recent_speed_window_expires_and_includes_stopped(self):
        stats = TrafficStats(1)
        trip = Vehicle.seeded(1, 0, "us101", "car")
        for tick in range(1, 7):
            frame = sample(("us101", Body(trip, 30, 10 if tick == 1 else 0)))
            stats.record(tick, [frame] * (STEPS + 1), [])
            if tick == 5:
                self.assertEqual(stats.current.roads["us101"].speed, 2)
        self.assertEqual(stats.current.roads["us101"].speed, 0)
        empty = sample()
        for tick in range(7, 12):
            stats.record(tick, [empty] * (STEPS + 1), [])
        self.assertIsNone(stats.current.roads["us101"].speed)

    def test_completed_credits_visited_roads_only_at_actual_departure(self):
        stats = TrafficStats(42)
        trip = Vehicle.seeded(42, 0, "us101", "car")
        frame = sample()
        for tick, road in enumerate(("us101", "surface", "bridge"), 1):
            frame = sample((road, Body(trip, 20, 5)))
            stats.record(tick, [frame] * (STEPS + 1), [trip.id] if tick == 1 else [])
            self.assertEqual(stats.current.completed, 0)
            self.assertTrue(all(r.completed == 0 for r in stats.current.roads.values()))
        frames = [frame] + [sample(departures=(trip,))] * STEPS
        readings = stats.record(4, frames, [])
        self.assertEqual(readings[0].completed, 0)
        self.assertEqual(readings[1].completed, 1)
        self.assertEqual(stats.current.completed, 1)
        self.assertEqual(
            {road: r.completed for road, r in stats.current.roads.items()},
            {"us101": 1, "i280": 0, "surface": 1, "freeway": 0, "bridge": 1},
        )

    def test_empty_map_and_demand_identity(self):
        first, second = TrafficStats(42), TrafficStats(42)
        first.record(1, [], [])
        second.record(1, [], [])
        self.assertEqual(first.current.wait, 0)
        self.assertEqual(first.demand, second.demand)
        old = first.demand
        first.record(2, [], [])
        self.assertNotEqual(first.demand, second.demand)
        self.assertEqual(old, (42, ((1, ()),)))
        self.assertNotEqual(TrafficStats(1).demand, TrafficStats(2).demand)
        frame = sample()
        first, second = TrafficStats(42), TrafficStats(42)
        first.record(1, [frame] * (STEPS + 1), ["a", "b"])
        second.record(1, [frame] * (STEPS + 1), ["b", "a"])
        self.assertEqual(first.demand, second.demand)
        third = TrafficStats(42)
        third.record(1, [frame] * (STEPS + 1), ["a", "c"])
        self.assertNotEqual(first.demand, third.demand)

    def run_scenario(self, initial, upgrade=None, dispatch=serial):
        city, flow, stats = City(42, interactive=True), TrafficFlow(), TrafficStats(42)
        city.build(initial)
        city.build("ramp")
        stopped = dict.fromkeys(PATHS, 0)
        outside = 0
        results = []
        completed = 0
        for tick in range(1, 61):
            if tick == upgrade:
                city.build("freeway")
            event = city.step(dispatch, flow=flow)
            readings = stats.record(tick, flow.frames, event["arrivals"])
            completed += len(event["crossings"])
            self.assertEqual(stats.current.completed, completed)
            for frame, reading in zip(flow.frames[1:], readings[1:], strict=True):
                outside += frame.outside
                for road in PATHS:
                    bodies = [
                        body for link, body in frame.bodies.values() if road == link
                    ]
                    stopped[road] += sum(body.speed == 0 for body in bodies)
                    self.assertEqual(reading.roads[road].onmap, len(bodies))
                    self.assertEqual(reading.roads[road].wait, stopped[road] / STEPS)
            self.assertEqual(stats.current.offmap_wait, outside / STEPS)
            self.assertEqual(
                stats.current.wait, (sum(stopped.values()) + outside) / STEPS
            )
            results.append(readings)
        self.assertEqual(stats.current.roads["bridge"].completed, completed)
        self.assertEqual(
            sum(stats.current.roads[r].completed for r in ("us101", "i280")), completed
        )
        self.assertEqual(
            sum(stats.current.roads[r].completed for r in ("surface", "freeway")),
            completed,
        )
        return stats, results

    def test_reference_runs_and_deterministic_delivery(self):
        surface, _ = self.run_scenario("surface")
        upgrade, readings = self.run_scenario("surface", 41)
        freeway, _ = self.run_scenario("freeway")
        repeated, repeated_readings = self.run_scenario(
            "surface", 41, reversed_delivery
        )
        self.assertEqual(
            [s.current.completed for s in (surface, upgrade, freeway)], [50, 70, 100]
        )
        for stats, expected in (
            (surface, 1388.417),
            (upgrade, 947.417),
            (freeway, 163.917),
        ):
            self.assertAlmostEqual(stats.current.wait, expected, places=3)
        self.assertEqual(surface.demand, upgrade.demand)
        self.assertEqual(upgrade.demand, freeway.demand)
        self.assertEqual(upgrade.demand, repeated.demand)
        self.assertEqual(readings, repeated_readings)


if __name__ == "__main__":
    unittest.main()
