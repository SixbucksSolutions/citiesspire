"""Headless topology and evidence checks for the illustrative shore inventory."""

import json
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from shore_inventory import build_network, inspect_direction, inventory, inventory_json


class ShoreInventoryTests(unittest.TestCase):
    def test_counts_and_evidence(self):
        value = inventory()
        for direction in ("east", "west"):
            lanes = [lane for lane in value.lanes if lane.direction == direction]
            self.assertEqual(sum(lane.role == "deck" for lane in lanes), 5)
            sf = [lane for lane in lanes if lane.shore == "sf"]
            oakland = [lane for lane in lanes if lane.shore == "oakland"]
            self.assertEqual(len(sf), 1)
            self.assertEqual(len(oakland), 3)
            self.assertEqual(sf[0].count_evidence.status, "estimated")
            self.assertTrue(
                all(lane.count_evidence.status == "sourced" for lane in oakland)
            )
            self.assertTrue(all(lane.evidence.source_version for lane in lanes))

    def test_routes_and_no_phantom_connections(self):
        network = build_network()
        for direction in ("east", "west"):
            report = inspect_direction(direction)
            self.assertEqual(
                report["path"],
                (
                    report["entry"],
                    f"{direction}.deck.D3",
                    report["exit"],
                ),
            )
            self.assertEqual(report["crossing_checks"], 10)
            self.assertEqual(report["crossing_routes"], 0)
            self.assertIsNone(report["deck_to_surface"])
            self.assertIsNone(report["surface_to_deck"])
            self.assertIsNone(
                network.route(f"{direction}.deck.D1", f"{direction}.sf.ramp.1")
            )
        self.assertIsNone(network.route("east.deck.D3", "west.deck.D3"))
        for movement in inventory().movements:
            self.assertEqual(
                network.legal((movement.from_lane, movement.to_lane)),
                movement.status != "absent",
            )

    def test_immutable_stable_identity_and_json(self):
        first, second = inventory(), inventory()
        self.assertEqual(first, second)
        self.assertEqual(inventory_json(), inventory_json())
        payload = json.loads(inventory_json())
        self.assertEqual(payload["version"], first.version)
        ids = [lane.id for lane in first.lanes] + [move.id for move in first.movements]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(
            all(lane.id.startswith("road_segment_") for lane in first.lanes)
        )
        self.assertTrue(
            all(lane.created_tick == lane.created_substep == 0 for lane in first.lanes)
        )
        with self.assertRaises(FrozenInstanceError):
            # Exercise the frozen dataclass at runtime as well as in Pyright.
            first.lanes[0].slot = "changed"  # pyright: ignore[reportAttributeAccessIssue]
        network = build_network()
        network.links.clear()
        self.assertTrue(build_network().links)
        self.assertEqual(first, inventory())

    def test_adapter_preserves_ids(self):
        network = build_network()
        for lane in inventory().lanes:
            self.assertEqual(network.links[lane.key].id, lane.id)

    def test_direction_cli_matches_read_api(self):
        for direction in ("east", "west"):
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).with_name("shore_inventory.py")),
                    "--direction",
                    direction,
                ],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            emitted = json.loads(result.stdout)
            expected = inspect_direction(direction)
            self.assertEqual(emitted, json.loads(json.dumps(expected)))
            self.assertEqual(emitted["path"][0], emitted["entry"])
            self.assertEqual(emitted["path"][-1], emitted["exit"])

    def test_bad_direction(self):
        with self.assertRaises(ValueError):
            inspect_direction("north")


if __name__ == "__main__":
    unittest.main()
