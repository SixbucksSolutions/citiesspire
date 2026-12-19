"""Reproduce the custom-layout exit stall and cover every allowed map grid point."""

import unittest
from math import inf, nextafter

from first_flow import LENGTHS, TICKS, demand, departure_front, simulate
from first_network import TIPS, ZONE, Plan


class DepartureTests(unittest.TestCase):
    def check_run(self, hub, blocked):
        plan = Plan(hub, frozenset(TIPS))
        routes = plan.lengths()
        frames = simulate(42, routes, blocked=blocked)
        final = frames[-1]
        trips = demand(42)
        self.assertEqual(
            (final["tick"], final["completed"], final["queued"], final["unfinished"]),
            (TICKS, len(trips), 0, 0),
        )
        left = [d for f in frames for d in f["departures"]]
        self.assertCountEqual([d["id"] for d in left], [t["id"] for t in trips])
        for d in left:
            a, b, c = routes[trips[d["slot"]]["origin"]]
            self.assertGreaterEqual(d["rear"], a + b + c)

    def test_player_layout(self):
        for blocked in (False, True):
            self.check_run((616, 424), blocked)

    def test_full_placement_grid(self):
        left, top, right, bottom = ZONE
        for x in range(left, right + 1, 8):
            for y in range(top, bottom + 1, 8):
                for blocked in (False, True):
                    with self.subTest(hub=(x, y), blocked=blocked):
                        self.check_run((x, y), blocked)

    def test_rear_clearance_at_rounding_boundary(self):
        for length in LENGTHS.values():
            edge = nextafter(1024.0 - length + 1, inf)
            limit = departure_front(edge, length)
            self.assertGreaterEqual(limit - length, edge)
            self.assertLess(nextafter(limit, -inf) - length, edge)
