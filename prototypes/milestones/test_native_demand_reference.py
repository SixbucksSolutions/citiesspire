"""Unit tests for the streaming workday demand reference."""

import json
import unittest
from typing import Any
from unittest.mock import patch

import day_demand
import sim_identity
from native_demand_reference import MAX_SEED, reference


class NativeDemandReferenceTests(unittest.TestCase):
    def test_merge_order_tie_breaking_and_identities(self):
        schedule = {
            "west": (
                day_demand.DemandSample(slot=0, second=10, truck=False),
                day_demand.DemandSample(slot=1, second=10, truck=True),
                day_demand.DemandSample(slot=2, second=30, truck=False),
            ),
            "east": (
                day_demand.DemandSample(slot=0, second=5, truck=True),
                day_demand.DemandSample(slot=1, second=10, truck=False),
                day_demand.DemandSample(slot=2, second=10, truck=True),
                day_demand.DemandSample(slot=3, second=40, truck=False),
            ),
        }
        calls: list[tuple[int, str]] = []

        def fake_demand(
            seed: int, direction: str
        ) -> tuple[day_demand.DemandSample, ...]:
            calls.append((seed, direction))
            return schedule[direction]

        with patch.object(day_demand, "demand", side_effect=fake_demand):
            lines = list(reference(42))

        self.assertEqual(calls, [(42, "west"), (42, "east")])
        self.assertEqual(len(lines), 7)

        rows = []
        for line in lines:
            self.assertIsInstance(line, bytes)
            self.assertTrue(line.endswith(b"\n"))
            parsed = json.loads(line)
            self.assertEqual(line, sim_identity.json_bytes(parsed) + b"\n")
            self.assertEqual(
                set(parsed),
                {"class", "direction", "driver", "second", "slot", "vehicle"},
            )
            rows.append(parsed)

        self.assertEqual(
            [(r["second"], r["direction"], r["slot"], r["class"]) for r in rows],
            [
                (5, "east", 0, "truck"),
                (10, "west", 0, "car"),
                (10, "west", 1, "truck"),
                (10, "east", 1, "car"),
                (10, "east", 2, "truck"),
                (30, "west", 2, "car"),
                (40, "east", 3, "car"),
            ],
        )

        west_slot0 = rows[1]
        east_slot0 = rows[0]
        expected_vehicle = schedule["west"][0].identity(42, "west")
        expected_driver = sim_identity.creation(
            42,
            "citizen",
            ("west", 0),
            created_tick=10,
            world=day_demand.WORLD,
        )
        self.assertEqual(west_slot0["vehicle"], expected_vehicle)
        self.assertEqual(west_slot0["driver"], expected_driver)
        self.assertTrue(west_slot0["vehicle"]["id"].startswith("vehicle_"))
        self.assertTrue(west_slot0["driver"]["id"].startswith("citizen_"))
        self.assertEqual(west_slot0["driver"]["type"], "citizen")
        self.assertEqual(west_slot0["driver"]["created_tick"], 10)
        self.assertEqual(west_slot0["driver"]["created_substep"], 0)
        self.assertNotEqual(west_slot0["vehicle"]["id"], west_slot0["driver"]["id"])
        self.assertNotEqual(west_slot0["driver"]["id"], east_slot0["driver"]["id"])

    def test_west_tail_when_east_empty(self):
        schedule = {
            "west": (day_demand.DemandSample(slot=0, second=12, truck=False),),
            "east": (),
        }
        with patch.object(day_demand, "demand", side_effect=lambda _s, d: schedule[d]):
            lines = list(reference(7))

        self.assertEqual(len(lines), 1)
        row = json.loads(lines[0])
        self.assertEqual(
            (row["direction"], row["second"], row["slot"]), ("west", 12, 0)
        )

    def test_east_only_when_west_empty(self):
        request = day_demand.DemandSample(0, 86399, True)
        with patch.object(day_demand, "demand", side_effect=[(), (request,)]):
            (row,) = reference(-7)
        east = json.loads(row)
        self.assertEqual(east["vehicle"], request.identity(-7, "east"))
        self.assertEqual(east["driver"]["created_tick"], 86399)

    def test_seed_bounds_and_invalid_seeds(self):
        with patch.object(day_demand, "demand", return_value=()):
            for seed in (-MAX_SEED, 0, MAX_SEED):
                with self.subTest(seed=seed):
                    self.assertEqual(list(reference(seed)), [])

        bad_seeds: tuple[Any, ...] = (
            True,
            False,
            1.5,
            "42",
            None,
            -(2**53),
            2**53,
        )
        for bad in bad_seeds:
            with self.subTest(seed=bad), self.assertRaises(ValueError):
                reference(bad)


if __name__ == "__main__":
    unittest.main()
