"""Demand totals, directionality, replay and stable creation contracts."""

import unittest
from itertools import pairwise

from day_demand import DAY, DIRECTIONS, demand, profile


class DemandTests(unittest.TestCase):
    def test_calibrated_totals_and_profile(self):
        requests = {direction: demand(42, direction) for direction in DIRECTIONS}
        self.assertEqual([len(requests[d]) for d in DIRECTIONS], [117000, 114000])
        self.assertEqual(sum(r.truck for rows in requests.values() for r in rows), 5960)
        for direction, rows in requests.items():
            self.assertEqual([r.slot for r in rows], list(range(len(rows))))
            self.assertTrue(all(0 <= r.second < DAY for r in rows))
            self.assertTrue(all(a.second <= b.second for a, b in pairwise(rows)))
            measured = [0] * 24
            for request in rows:
                measured[request.second // 3600] += 1
            self.assertEqual(tuple(measured), profile(direction))
        west, east = profile("west"), profile("east")
        self.assertGreater(sum(west[4:10]), sum(west[13:19]))
        self.assertGreater(sum(east[13:19]), sum(east[4:10]))
        self.assertEqual((west.index(max(west)), max(west)), (4, 9368))
        self.assertEqual((east.index(max(east)), max(east)), (13, 8542))

    def test_replay_seed_and_identity(self):
        rows = demand(7, "west")
        self.assertEqual(rows, demand(7, "west"))
        other = demand(8, "west")
        self.assertNotEqual(rows, other)
        self.assertEqual(sum(r.truck for r in rows), sum(r.truck for r in other))
        request = rows[4321]
        identity = request.identity(7, "west")
        self.assertEqual(identity, request.identity(7, "west"))
        self.assertTrue(identity["id"].startswith("vehicle_"))
        self.assertEqual(identity["created_tick"], request.second)
        self.assertEqual(identity["created_substep"], 0)
        self.assertNotEqual(identity["id"], request.identity(7, "east")["id"])

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            profile("north")
        with self.assertRaises(ValueError):
            demand(True, "west")


if __name__ == "__main__":
    unittest.main()
