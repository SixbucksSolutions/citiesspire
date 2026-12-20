"""Exact current-state queries through the locally compiled Rust ABI."""

import shutil
import unittest

from choice_flow import Body, ahead, demand
from native_leader import build


@unittest.skipUnless(shutil.which("rustc"), "local Rust compiler absent")
class NativeLeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library = build()

    def setUp(self):
        trips = demand(42)
        self.cars = [Body(trips[slot], 2) for slot in (0, 2, 7, 11)]
        self.lookup = self.library.lookup()

    def assert_queries(self):
        for body in self.cars:
            for lane in (1, 2, 3):
                self.assertIs(
                    self.lookup.find(body, self.cars, lane),
                    ahead(body, self.cars, lane),
                )

    def test_ties_sparse_slots_and_no_leader(self):
        self.cars.reverse()
        self.lookup.begin_step(1, self.cars)
        self.assert_queries()
        leader = self.lookup.find(self.cars[0], self.cars, 2)
        assert leader is not None
        self.assertEqual(leader.trip["slot"], 0)

    def test_fraction_changes_reservations_and_departure(self):
        for index, body in enumerate(self.cars):
            body.x = 10 + index * 0.00000000000001
        self.lookup.begin_step(2, self.cars)
        self.assert_queries()
        body = self.cars[1]
        body.target = 3
        self.lookup.update(body)
        self.assert_queries()
        body.lane, body.target = 3, None
        body.x = 11.125000000000002
        self.lookup.update(body)
        self.assert_queries()
        self.lookup.remove(body)
        self.cars.remove(body)
        self.assert_queries()
        self.lookup.begin_step(3, self.cars)
        self.assert_queries()

    def test_empty_then_admission_and_independent_mirrors(self):
        self.lookup.begin_step(0, [])
        self.lookup.begin_step(1, self.cars)
        second = self.library.lookup()
        second.begin_step(1, self.cars)
        self.lookup.remove(self.cars[1])
        self.assertIs(
            second.find(self.cars[0], self.cars, 2),
            ahead(self.cars[0], self.cars, 2),
        )
        self.assertIs(build(), self.library)
        self.assertIn("host:", self.library.toolchain)

    def test_reject_duplicate_or_out_of_range_slots_and_lanes(self):
        self.cars[1].trip = dict(self.cars[0].trip)
        with self.assertRaisesRegex(ValueError, "unique"):
            self.lookup.begin_step(0, self.cars)
        self.cars[1].trip = {**self.cars[1].trip, "slot": 1 << 64}
        with self.assertRaisesRegex(ValueError, "64-bit"):
            self.lookup.begin_step(0, self.cars)
        self.cars[1].trip["slot"] = 2
        self.lookup.begin_step(0, self.cars)
        with self.assertRaisesRegex(ValueError, "lane"):
            self.lookup.find(self.cars[0], self.cars, 64)
        self.cars[0].target = 64
        with self.assertRaisesRegex(ValueError, "lane"):
            self.lookup.update(self.cars[0])


if __name__ == "__main__":
    unittest.main()
