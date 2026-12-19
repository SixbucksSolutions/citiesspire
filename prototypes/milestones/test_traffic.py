"""Prove that pacing, batching and graph declaration order leave traffic intact."""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from uuid import RFC_4122

from sim_identity import parse_id
from traffic import City, Clock
from turn import (
    TurnGraph,
    Vehicle,
    candidate,
    freight_first,
    oldest_first,
    regional_demand,
    vehicle_id,
)


def serial(work, items):
    return work(items)


def reverse_batches(work, items):
    """Force the opposite order, with uneven partition sizes."""
    return work(items[3:]) + work(items[1:3]) + work(items[:1])


class TurnTests(unittest.TestCase):
    def test_known_seeded_vehicle_identity(self):
        self.assertEqual(
            candidate(42, 5),
            Vehicle(5, "i280", "truck", "vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088"),
        )

    def test_seeded_uuid_identity_preserves_seed42_demand_and_traffic(self):
        trips = [trip for slot in range(960) if (trip := candidate(42, slot))]
        self.assertEqual(len(trips), 148)
        legacy = [[v.slot, v.origin, v.kind] for v in trips]
        self.assertEqual(
            hashlib.sha256(json.dumps(legacy).encode()).hexdigest(),
            "045c00cc4e8dd75cdd714aec2c74a8c5ced9b4555833d641ba0c79f0bf46b69d",
        )
        slots = {trip.id: trip.slot for trip in trips}
        self.assertEqual(len(slots), len(trips))
        for trip in trips:
            parsed = parse_id(trip.id, "vehicle")
            self.assertEqual(f"vehicle_{parsed}", trip.id)
            self.assertEqual(parsed.version, 4)
            self.assertEqual(parsed.variant, RFC_4122)
            self.assertEqual(trip.id, vehicle_id(42, trip.slot))
            self.assertNotEqual(trip.id, vehicle_id(43, trip.slot))
        city = City(42)
        events = [city.step(serial) for _ in range(60)]
        for event in events:
            event["arrivals"] = [slots[ident] for ident in event["arrivals"]]
            for trip in event["crossings"]:
                self.assertEqual(trip["slot"], slots[trip["id"]])
                trip["id"] = trip.pop("slot")
        self.assertEqual(
            hashlib.sha256(json.dumps(events, sort_keys=True).encode()).hexdigest(),
            "525430a57d7d4404fea910880704226396ac6ac1c88fad4a6e5146de98f035b2",
        )

    def test_uuid_reconstruction_ignores_partitions_and_road_choices(self):
        surface, freeway = City(42, interactive=True), City(42, interactive=True)
        for city, road in ((surface, "surface"), (freeway, "freeway")):
            city.build(road)
            city.build("ramp")
        for tick in range(1, 61):
            demand = regional_demand(42, tick, dispatch=serial)
            self.assertEqual(
                demand, regional_demand(42, tick, dispatch=reverse_batches)
            )
            self.assertEqual(
                surface.step(serial)["arrivals"],
                freeway.step(reverse_batches)["arrivals"],
            )

    def test_gateway_access_and_vehicle_conservation(self):
        city = City(42)
        arrived, crossed, awards = set(), set(), []
        for tick in range(1, 61):
            event = city.step(serial)
            if tick < 6:
                self.assertEqual(event["arrivals"], [])
            for trip in event["crossings"]:
                if tick < 21:
                    self.assertEqual(trip["origin"], "us101")
                self.assertNotIn(trip["id"], crossed)
                crossed.add(trip["id"])
            arrived.update(event["arrivals"])
            self.assertEqual(arrived - crossed, {v.id for v in city.waiting})
            self.assertTrue(crossed <= arrived)
            awards.extend(event["awards"])
        self.assertTrue(city.waiting)
        self.assertEqual(
            awards, ["city.regional-connector", "city.full-throttle", "city.crossroads"]
        )

    def test_policy_swap_and_stable_ties(self):
        trips = (
            Vehicle.seeded(42, 2, "i280", "car"),
            Vehicle.seeded(42, 3, "us101", "car"),
            Vehicle.seeded(42, 4, "i280", "truck"),
        )
        # UUID lexical order reverses the cars' departure order.
        self.assertGreater(trips[0].id, trips[1].id)
        self.assertEqual(oldest_first(trips), trips[:2])
        self.assertEqual(freight_first(trips), (trips[2], trips[0]))

    def test_bad_bindings_and_same_turn_cycle_rejected(self):
        graph = TurnGraph.load().definition()
        with self.assertRaisesRegex(ValueError, "same-turn cycle"):
            TurnGraph({**graph, "eligible": ["join_queue", "waiting", "arrivals"]})
        for selection in [
            ["missing"],
            ["oldest_first", "roads"],
            ["oldest_first", "absent"],
        ]:
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                TurnGraph({**graph, "crossings": selection})

    def test_mod_changes_results_but_file_order_is_irrelevant(self):
        graph = TurnGraph.load().definition()
        graph["crossings"] = ["freight_first", "eligible"]
        city = City(42, TurnGraph(graph))
        reversed_city = City(42, TurnGraph(dict(reversed(graph.items()))))
        stock = City(42)
        changed = False
        for _ in range(36):
            events = city.step(serial)
            self.assertEqual(events, reversed_city.step(reverse_batches))
            self.assertEqual(city.waiting, reversed_city.waiting)
            changed |= events["crossings"] != stock.step(serial)["crossings"]
        self.assertTrue(changed)


class TimingTests(unittest.TestCase):
    def test_pauses_and_speed_changes_match_the_same_unpaced_run(self):
        baseline = City(42)
        expected = [baseline.step(serial) for _ in range(60)]
        clock, city = Clock(), City(42)
        actual = []
        for frame in range(800):
            if frame in (41, 103, 180, 240):
                clock.control(" ")
            if frame in (64, 127, 390):
                clock.control("2" if frame == 127 else "3")
            due = clock.due(100_000_000)
            if clock.paused:
                self.assertFalse(due)
            if due:
                actual.append(city.step(reverse_batches))
            if city.tick == 60:
                break
        self.assertEqual(expected, actual)
        self.assertEqual(city.waiting, baseline.waiting)

    def test_clock_rates_and_pause(self):
        for key, rate in [("1", 1), ("2", 2), ("3", 4)]:
            clock = Clock()
            clock.control(key)
            self.assertEqual(sum(clock.due(10_000_000) for _ in range(100)), rate)
            clock.control(" ")
            self.assertFalse(clock.due(100_000_000_000))
            clock.control(" ")
            self.assertFalse(clock.due(0))

    def test_compute_bound_16x_falls_to_8x_and_recovers(self):
        clock = Clock(speed=16)
        now = 0
        city, reference = City(42), City(42)
        for cost, expected in [(62_500_000, 16), (125_000_000, 8), (62_500_000, 16)]:
            measured = None
            for _ in range(9):
                now += cost
                self.assertTrue(clock.due(cost))
                self.assertEqual(city.step(reverse_batches), reference.step(serial))
                measured = clock.completed(now)
            self.assertEqual(measured, expected)
        self.assertEqual(clock.speed, 16)
        self.assertEqual(city.tick, 27)
        clock.control(" ")
        clock.control(" ")
        self.assertIsNone(clock.completed(now + 5_000_000_000))

    def test_seed_workers_and_process_hash_order(self):
        def trace(seed, workers, hash_seed):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    Path(__file__).with_name("traffic.py"),
                    "--batch",
                    "--workers",
                    str(workers),
                    "--seed",
                    str(seed),
                ],
                env={**os.environ, "PYTHONHASHSEED": str(hash_seed)},
            )

        baseline = trace(42, 1, 111)
        self.assertEqual(len(baseline.splitlines()), 60)
        self.assertEqual(baseline, trace(42, 7, 222))
        self.assertNotEqual(baseline, trace(43, 7, 222))


if __name__ == "__main__":
    unittest.main()
