"""Two-way geometry, movement authority and legacy compatibility checks."""

import unittest
from math import dist

from first_network import (
    BRIDGE,
    HUB,
    REVERSE,
    SOUTH,
    TIPS,
    Plan,
    example,
    lane,
    opposing_lane,
)


class RegionalNetworkTests(unittest.TestCase):
    def test_legacy_and_example(self):
        self.assertEqual(set(example().routes), set(SOUTH))
        self.assertFalse(example().two_way)
        plan = example(two_way=True)
        self.assertEqual(plan.hub, (616, 424))
        self.assertTrue(plan.snapshot()["two_way"])
        self.assertEqual(set(plan.routes), set(SOUTH + REVERSE))
        self.assertTrue(plan.draw(HUB, (584, 416)).two_way)

    def test_route_authority_and_independent_bans(self):
        for key in SOUTH + REVERSE:
            plan = example(True)
            banned = plan.toggle(key)
            self.assertTrue(banned.connected(key))
            self.assertEqual(set(banned.routes), set(plan.routes) - {key})
            self.assertEqual(banned.toggle(key), plan)
        for arms in (frozenset(), frozenset(SOUTH), frozenset((BRIDGE,))):
            plan = Plan((616, 424) if arms else None, arms, two_way=True)
            self.assertFalse(plan.routes)
            for key in SOUTH + REVERSE:
                self.assertFalse(plan.connected(key))
                with self.assertRaises(ValueError):
                    plan.toggle(key)
        for key in REVERSE:
            self.assertFalse(example().connected(key))
            with self.assertRaises(ValueError):
                example().toggle(key)

    def test_grid_joins_lengths_and_opposing_lanes(self):
        for x in range(520, 625, 8):
            for y in range(352, 489, 8):
                hub = (x, y)
                plan = Plan(hub, frozenset(TIPS), two_way=True)
                self.assertEqual(plan.routes["to_us101"][0], plan.routes["to_i280"][0])
                for key, (entry, box, exit_path) in plan.routes.items():
                    self.assertLess(dist(entry.at(entry.length), box.at(0)), 1e-8)
                    self.assertLess(dist(box.at(box.length), exit_path.at(0)), 1e-8)
                    self.assertEqual(
                        plan.lengths()[key],
                        (entry.length, box.length, exit_path.length),
                    )
                    self.assertLess(
                        dist(plan.point(key, entry.length), box.at(0)), 1e-8
                    )
                    self.assertLess(
                        dist(
                            plan.point(key, entry.length + box.length), exit_path.at(0)
                        ),
                        1e-8,
                    )
                for arm in TIPS:
                    forward = lane(arm, hub)
                    backward = tuple(reversed(opposing_lane(arm, hub)))
                    # Each pair follows a distinct side of its shared road.
                    for a, b in zip(forward, backward, strict=True):
                        self.assertGreater(dist(a, b), 7.9)
                north = plan.routes["i280"][1].points
                south = tuple(reversed(plan.routes["to_i280"][1].points))
                for a, b in zip(north, south, strict=True):
                    self.assertGreater(dist(a, b), 7.9)


if __name__ == "__main__":
    unittest.main()
