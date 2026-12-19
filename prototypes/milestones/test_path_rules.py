"""Deterministic directed-path restriction and edit regression checks."""

import unittest
from dataclasses import replace

from path_rules import LINKS, MOVES, NORTH, SOUTH, Network


class PathRulesTests(unittest.TestCase):
    def test_preview_and_both_returns(self):
        network = Network()
        for direct, loop in ((SOUTH, "west_loop"), (NORTH, "east_loop")):
            alternate = direct[:-1] + (loop, direct[-1])
            self.assertEqual(network.paths(direct[0], direct[-1]), (direct, alternate))
            self.assertEqual(network.route(direct[0], direct[-1]), direct)
            self.assertEqual(network.route(direct[0], direct[-1], (direct,)), alternate)
            self.assertFalse(network.legal(direct, (direct,)))
            self.assertTrue(network.legal(alternate, (direct,)))

    def test_independent_lefts_and_through_survive(self):
        network = Network()
        for path in (
            ("s_in", "ba", "w_out"),
            ("e_in", "ba", "s_out"),
            ("e_in", "ba", "w_out"),
            ("w_in", "ab", "e_out"),
            ("n_in", "ab", "e_out"),
            ("w_in", "ab", "n_out"),
        ):
            self.assertTrue(network.legal(path, (SOUTH, NORTH)))
            self.assertEqual(network.route(path[0], path[-1], (SOUTH, NORTH)), path)

    def test_history_decides_median_exit(self):
        network = Network()
        self.assertEqual(
            network.route("ba", "s_out", (SOUTH,), history=("s_in",)),
            ("ba", "west_loop", "s_out"),
        )
        self.assertEqual(
            network.route("ba", "s_out", (SOUTH,), history=("e_in",)),
            ("ba", "s_out"),
        )
        self.assertIsNone(network.route("ba", "s_out", history=("n_in",)))

    def test_edits_report_stale_rules_preserve_unaffected(self):
        network = Network()
        del network.links["west_loop"]
        self.assertIsNone(network.route("s_in", "s_out", (SOUTH,)))
        network.moves["ba"] = ("w_out",)
        inspections = network.inspect_rules((SOUTH, NORTH))
        self.assertFalse(inspections[0].valid)
        self.assertIn("turn", inspections[0].reason)
        self.assertTrue(inspections[1].valid)
        self.assertEqual(
            network.route("n_in", "n_out", (NORTH,)),
            ("n_in", "ab", "east_loop", "n_out"),
        )
        self.assertEqual(MOVES["ba"], ("s_out", "w_out", "west_loop"))
        self.assertIn("west_loop", LINKS)

    def test_reject_disconnected_lane_and_missing_paths(self):
        network = Network()
        for path in ((), ("missing",), ("s_in", "s_out"), ("s_in", "e_in")):
            self.assertFalse(network.legal(path))
        network.links["ba"] = replace(network.links["ba"], lane=2)
        self.assertFalse(network.legal(SOUTH))
        self.assertIsNone(network.route("s_in", "s_out"))
        self.assertFalse(network.inspect_rules((SOUTH,))[0].valid)

    def test_overlapping_rules_and_stable_ties(self):
        network = Network()
        bans = (SOUTH, ("ba", "west_loop", "s_out"))
        self.assertIsNone(network.route("s_in", "s_out", bans))
        backwards = Network(
            dict(reversed(tuple(LINKS.items()))), dict(reversed(tuple(MOVES.items())))
        )
        self.assertEqual(
            network.paths("s_in", "s_out"), backwards.paths("s_in", "s_out")
        )
        self.assertEqual(
            [link.id for link in LINKS.values()],
            [Network().links[key].id for key in LINKS],
        )

    def test_revisited_link_keeps_distinct_restriction_history(self):
        network = Network()
        network.moves["ba"] += ("ab",)
        network.moves["ab"] += ("ba",)
        expected = ("s_in", "ba", "ab", "ba", "s_out")
        self.assertEqual(network.route("s_in", "s_out", (SOUTH,)), expected)
        self.assertTrue(network.legal(expected, (SOUTH,)))
        self.assertIsNone(network.route("s_in", "missing", (SOUTH,)))


if __name__ == "__main__":
    unittest.main()
