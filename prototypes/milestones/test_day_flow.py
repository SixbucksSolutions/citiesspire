"""Causal bridge queues retain finite storage and nominal service rates."""

import unittest
from itertools import pairwise

from day_demand import DemandSample
from day_flow import (
    DECK_SECONDS,
    EXIT_SECONDS,
    FEED_SECONDS,
    FREE_SECONDS,
    lane_parts,
    settings,
    simulate,
)


class DayFlowTests(unittest.TestCase):
    def test_free_flow_and_lane_identity(self):
        for direction in ("west", "east"):
            for lanes in range(1, 7):
                (journey,) = simulate((DemandSample(0, 12, False),), direction, lanes)
                self.assertEqual(journey.finished, 12 + FREE_SECONDS)
                self.assertEqual(journey.lane, 1)
                parts = lane_parts(direction, lanes)
                self.assertEqual(len({part.id for part in parts}), lanes)
                self.assertEqual(parts[:1], lane_parts(direction, 1))
                self.assertEqual(tuple(simulate((), direction, lanes)), ())

    def test_finite_storage_and_spillback(self):
        requests = tuple(DemandSample(i, 0, i % 7 == 0) for i in range(18000))
        result = tuple(simulate(requests, "west", 6))
        config = settings("west", 6)
        for index, journey in enumerate(result):
            self.assertGreaterEqual(journey.admitted, journey.request.second)
            self.assertGreaterEqual(journey.entered, journey.admitted + FEED_SECONDS)
            self.assertGreaterEqual(journey.received, journey.entered + DECK_SECONDS)
            self.assertGreaterEqual(journey.finished, journey.received + EXIT_SECONDS)
            for capacity, admission, releases in (
                (config["feed_slots"], journey.admitted, "entered"),
                (config["deck_slots"], journey.entered, "received"),
                (config["exit_slots"], journey.received, "finished"),
            ):
                if index >= capacity:
                    self.assertGreaterEqual(
                        admission, getattr(result[index - capacity], releases)
                    )
        for previous, current in pairwise(result):
            self.assertLessEqual(previous.entered, current.entered)
            self.assertLessEqual(previous.received, current.received)
            self.assertLessEqual(previous.finished, current.finished)
        self.assertTrue(any(j.received > j.entered + DECK_SECONDS for j in result))
        self.assertTrue(any(j.entered > j.admitted + FEED_SECONDS for j in result))
        self.assertGreater(result[-1].admitted, 0)

    def test_nominal_capacity_and_truck_penalty(self):
        cars = tuple(DemandSample(i, 0, False) for i in range(5000))
        trucks = tuple(DemandSample(i, 0, True) for i in range(5000))
        car_run = tuple(simulate(cars, "east", 1))
        truck_run = tuple(simulate(trucks, "east", 1))
        self.assertEqual(car_run[-1].finished - car_run[0].finished, 4999 * 2)
        self.assertEqual(truck_run[-1].finished - truck_run[0].finished, 4999 * 4)
        wide = tuple(simulate(cars, "west", 6))
        # Integer publication adds less than one second of rounding error.
        self.assertLess(abs(wide[-1].finished - FREE_SECONDS - 4999 * 3600 / 6500), 1)

    def test_prefix_replay_and_long_drain(self):
        requests = tuple(DemandSample(i, i // 10, True) for i in range(70000))
        full = tuple(simulate(requests, "west", 1))
        self.assertEqual(full[:100], tuple(simulate(requests[:100], "west", 1)))
        self.assertGreater(full[-1].finished, 72 * 3600)
        self.assertEqual(len(full), len(requests))

    def test_invalid_inputs(self):
        for direction, lanes in (
            ("north", 1),
            ("west", 0),
            ("east", 7),
            ("west", True),
        ):
            with self.assertRaises(ValueError):
                tuple(simulate((), direction, lanes))
        for seconds in ((-1,), (2, 1)):
            with self.assertRaises(ValueError):
                tuple(
                    simulate(
                        tuple(DemandSample(i, t, False) for i, t in enumerate(seconds)),
                        "west",
                        1,
                    )
                )


if __name__ == "__main__":
    unittest.main()
