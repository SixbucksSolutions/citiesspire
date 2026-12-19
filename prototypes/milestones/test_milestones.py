"""Regression checks for sampled rules, subscriptions and stock/mod parity."""

import tempfile
import unittest
from pathlib import Path

from demo import GATEWAYS, STOCK, scenario, two_way
from milestones import MilestoneSystem
from roads import Connectivity

MOD = STOCK.with_name("example-mod.toml")


def names(result):
    return [event.name for event in result.unlocked]


class MilestoneTests(unittest.TestCase):
    def sweep(self, system: MilestoneSystem, second: int):
        result = system.advance(second)
        if result is None:
            self.fail(f"Expected a sweep at second {second}")
        return result

    def test_demo_runs_the_same_pack_alone_or_with_stock(self):
        for packs, count in [([STOCK], 8), ([MOD], 1), ([STOCK, MOD], 9)]:
            with self.subTest(packs=packs):
                system = MilestoneSystem(packs)
                awards = []
                for _ in scenario(system):
                    awards.extend(names(system.advance(system.next_check)))
                self.assertEqual(len(set(awards)), count)
                self.assertEqual(len(awards), count)
                self.assertEqual("Morning Express" in awards, MOD in packs)

    def test_low_frequency_preserves_peaks_and_awards_only_once(self):
        system = MilestoneSystem([STOCK], interval_seconds=12)
        system.population_changed(1_000_000)
        system.population_changed(0)
        self.assertIsNone(system.advance(11))
        self.assertEqual(names(system.advance(12)), ["First Arrival", "Metropolis"])
        self.assertIsNone(system.advance(12))
        system.population_changed(1_000_001)
        self.assertEqual(self.sweep(system, 100).checked, ())
        self.assertEqual(system.next_check, 112)

    def test_only_the_latest_topology_is_sampled(self):
        system = MilestoneSystem([STOCK])
        roads = two_way("us101", "bay_bridge", "surface")
        bypass = two_way("us101", "bay_bridge", "freeway")
        system.roads_changed(Connectivity(GATEWAYS, bypass))
        system.roads_changed(Connectivity(GATEWAYS, roads))
        self.assertEqual(names(system.advance(5)), ["Regional Connector"])
        self.assertEqual(self.sweep(system, 10).checked, ())
        system.roads_changed(Connectivity(GATEWAYS, roads + bypass))
        self.assertEqual(names(system.advance(15)), ["Full Throttle"])

    def test_combined_rule_wakes_on_either_dependency_only(self):
        system = MilestoneSystem([MOD])
        system.population_changed(10_000)
        self.assertFalse(self.sweep(system, 5).unlocked)
        system.export_completed()
        self.assertEqual(self.sweep(system, 10).checked, ())
        bypass = two_way("us101", "bay_bridge", "freeway")
        system.roads_changed(Connectivity(GATEWAYS, bypass))
        self.assertEqual(names(system.advance(15)), ["Morning Express"])
        system.population_changed(15_000)
        self.assertEqual(self.sweep(system, 20).checked, ())

    def test_duplicate_ids_and_bad_intervals_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate milestone id"):
            MilestoneSystem([STOCK, STOCK])
        for interval in [0, -1, 1.5, True]:
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                MilestoneSystem([MOD], interval_seconds=interval)

    def test_custom_conditions_validate_all_branches_at_load_time(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "local.toml"

            def load(when):
                path.write_text(
                    f'[[milestone]]\nid="local.test"\nname="Local"\nwhen="{when}"\n',
                    encoding="utf-8",
                )
                return MilestoneSystem([path])

            system = load("exports > 1 or (not completed('test') and population == 0)")
            self.assertEqual(names(system.advance(5)), ["Local"])
            for invalid in [
                "unknown >= 1",
                "population > True",
                "population == 1 == 2",
                "population == 0 or any_connected('local')",
                "connected('a')",
                "completed(population)",
                "population.__class__",
                "open('test')",
            ]:
                with (
                    self.subTest(invalid=invalid),
                    self.assertRaisesRegex(ValueError, "local.test"),
                ):
                    load(invalid)


if __name__ == "__main__":
    unittest.main()
