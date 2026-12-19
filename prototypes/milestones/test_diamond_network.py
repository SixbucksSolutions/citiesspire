"""Lane access, grade separation and frozen catalog regression checks."""

import unittest
from dataclasses import FrozenInstanceError

from diamond_network import MOVEMENTS, STOCK, Diamond
from sim_identity import json_bytes, parse_id


class DiamondNetworkTests(unittest.TestCase):
    def test_all_movements_and_single_lost_access(self):
        arm = STOCK.without_ramp("eb_off")
        self.assertEqual(len(MOVEMENTS), 12)
        lost = []
        detours = []
        for origin, destination in MOVEMENTS:
            base = STOCK.route(origin, destination)
            edited = arm.route(origin, destination)
            self.assertIsNotNone(base)
            assert base is not None
            self.assertTrue(STOCK.network().legal(base))
            if edited is None:
                lost.append((origin, destination))
            else:
                self.assertTrue(arm.network().legal(edited))
                if "next_exit" in edited:
                    detours.append((origin, destination))
        self.assertEqual(lost, [("W", "S")])
        self.assertEqual(detours, [("W", "N")])
        self.assertEqual(STOCK.route("W", "N"), ("eb_outer", "eb_off", "ba", "n_out"))
        self.assertEqual(arm.route("W", "N"), ("eb_inner", "eb_main", "next_exit"))
        self.assertEqual(STOCK.route("W", "E"), arm.route("W", "E"))

    def test_grade_separation_and_lane_commitment(self):
        network = STOCK.network()
        self.assertFalse(network.legal(("eb_inner", "eb_off")))
        self.assertFalse(network.legal(("eb_outer", "eb_main")))
        self.assertFalse(network.legal(("eb_main", "ba")))
        self.assertFalse(network.legal(("eb_on", "next_exit")))
        self.assertIsNone(network.route("eb_outer", "eb_out"))
        self.assertIsNone(network.route("eb_off", "eb_out", history=("eb_inner",)))
        self.assertEqual(STOCK.level("F"), 1)
        self.assertEqual(STOCK.level("A"), 0)

    def test_frozen_independent_versions_and_fresh_graphs(self):
        before = json_bytes(STOCK.snapshot())
        arm = STOCK.without_ramp("eb_off")
        with self.assertRaises(FrozenInstanceError):
            setattr(arm, "missing", None)  # noqa: B010 - intentionally test frozen writes
        graph = STOCK.network()
        graph.links.clear()
        graph.moves.clear()
        self.assertEqual(before, json_bytes(STOCK.snapshot()))
        self.assertNotIn("eb_off", arm.network().links)
        self.assertIn("eb_off", STOCK.network().links)
        self.assertEqual(arm.snapshot(), Diamond(2, "eb_off").snapshot())
        self.assertNotEqual(STOCK.id, arm.id)

    def test_snapshot_id_storage_and_lane_catalog(self):
        stock = STOCK.snapshot()
        arm = STOCK.without_ramp("eb_off").snapshot()
        parse_id(stock["id"], "interchange")
        lanes = stock["links"]
        self.assertEqual(len({row["part"]["id"] for row in lanes}), len(lanes))
        self.assertEqual({part.key for part in STOCK.parts}, set(STOCK.network().links))
        for row in lanes:
            parse_id(row["id"], "road-segment")
            parse_id(row["part"]["id"], "lane")
            self.assertEqual(row["lane"], 1)
            self.assertGreater(row["capacity"], 0)
            self.assertEqual(row["created_tick"], 0)
        retained = {row["key"]: row["id"] for row in arm["links"]}
        self.assertTrue(
            all(
                retained[row["key"]] == row["id"]
                for row in lanes
                if row["key"] != "eb_off"
            )
        )
        for junction in stock["junctions"]:
            parse_id(junction["id"], "junction")
            self.assertEqual(junction["signal"], junction["key"] in ("A", "B"))

    def test_invalid_edits_and_movements(self):
        for key in ("wb_off", "n_in", "unknown"):
            with self.assertRaises(ValueError):
                STOCK.without_ramp(key)
        with self.assertRaises(ValueError):
            STOCK.route("N", "N")
        with self.assertRaises(ValueError):
            Diamond(3)


if __name__ == "__main__":
    unittest.main()
