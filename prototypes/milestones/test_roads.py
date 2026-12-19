"""Executable examples of legal gateway connectivity."""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from roads import MODES, Connectivity


def both(source, target, kind="freeway"):
    return [(source, target, kind), (target, source, kind)]


class ConnectivityTests(unittest.TestCase):
    def test_each_mode_is_computed_only_on_first_query(self):
        compute = Connectivity._precompute
        with patch.object(
            Connectivity, "_precompute", autospec=True, side_effect=compute
        ) as compute_spy:
            graph = Connectivity(["a", "b"], both("a", "b"))
            compute_spy.assert_not_called()
            self.assertTrue(graph.connected("a", "b", "road"))
            self.assertTrue(graph.any_connected("road"))
            self.assertTrue(graph.all_connected("road"))
            compute_spy.assert_called_once_with(graph, "road")
            self.assertTrue(graph.all_connected("freeway"))
            self.assertTrue(graph.any_connected("freeway"))
            self.assertEqual(compute_spy.call_count, 2)
            compute_spy.assert_called_with(graph, "freeway")

    def test_asymmetric_moves_are_not_reciprocal(self):
        graph = Connectivity(["a", "b"], [("a", "b", "freeway")])
        for mode in MODES:
            self.assertFalse(graph.connected("a", "b", mode))
            self.assertFalse(graph.connected("b", "a", mode))
            self.assertFalse(graph.any_connected(mode))

    def test_surface_shortcut_is_only_road_connectivity(self):
        graph = Connectivity(
            ["a", "b"],
            [("a", "x", "freeway"), ("x", "b", "ramp"), ("b", "a", "surface")],
        )
        self.assertTrue(graph.connected("a", "b", "road"))
        self.assertFalse(graph.connected("a", "b", "freeway"))

    def test_alternate_freeway_path_survives_surface_shortcut(self):
        graph = Connectivity(
            ["a", "b"],
            both("a", "b", "surface") + both("a", "x") + both("x", "b", "ramp"),
        )
        for mode in MODES:
            self.assertTrue(graph.connected("a", "b", mode))
            self.assertTrue(graph.connected("b", "a", mode))
            self.assertTrue(graph.all_connected(mode))

    def test_ramps_are_legal_in_both_modes(self):
        graph = Connectivity(["a", "b"], both("a", "b", "ramp"))
        for mode in MODES:
            self.assertTrue(graph.connected("a", "b", mode))

    def test_absent_same_and_interior_nodes_are_not_pairs(self):
        graph = Connectivity(["a", "b"], both("a", "x") + both("x", "b"))
        for source, target in [("a", "a"), ("a", "missing"), ("a", "x")]:
            self.assertFalse(graph.connected(source, target, "road"))

    def test_any_and_all(self):
        partial = Connectivity(["a", "b", "c"], both("a", "b"))
        complete = Connectivity(
            ["a", "b", "c"], both("a", "b") + both("b", "c") + both("a", "c")
        )
        for mode in MODES:
            self.assertTrue(partial.any_connected(mode))
            self.assertFalse(partial.all_connected(mode))
            self.assertTrue(complete.all_connected(mode))
            for gateways in [[], ["a"]]:
                graph = Connectivity(gateways, [])
                self.assertFalse(graph.any_connected(mode))
                self.assertFalse(graph.all_connected(mode))

    def test_gateway_cannot_be_an_intermediate_node(self):
        graph = Connectivity(["a", "b", "c"], both("a", "b") + both("b", "c"))
        for mode in MODES:
            self.assertTrue(graph.connected("a", "b", mode))
            self.assertTrue(graph.connected("b", "c", mode))
            self.assertFalse(graph.connected("a", "c", mode))
            self.assertFalse(graph.all_connected(mode))

    def test_immutable_snapshot_accepts_generators(self):
        links = both("a", "b")
        graph = Connectivity(iter(["a", "b"]), iter(links))
        links.clear()
        self.assertTrue(graph.all_connected("freeway"))
        with self.assertRaises(FrozenInstanceError):
            graph.gateways = ()  # pyright: ignore[reportAttributeAccessIssue] - intentional runtime validation
        self.assertIsInstance(graph.links, tuple)

    def test_reject_invalid_inputs(self):
        for gateways in [["a", "a"], [""], ["  "], "ab", [1]]:
            with (
                self.subTest(gateways=gateways),
                self.assertRaises((TypeError, ValueError)),
            ):
                Connectivity(gateways, [])
        for links in [
            [("a", "b")],
            [("a", "b", "rail")],
            [(None, "b", "ramp")],
            [("a", "b", [])],
        ]:
            with self.subTest(links=links), self.assertRaises((TypeError, ValueError)):
                Connectivity(["a", "b"], links)
        graph = Connectivity(["a", "b"], [])
        for mode in ["invalid", None, []]:
            for operation in [graph.any_connected, graph.all_connected]:
                with self.assertRaises(ValueError):
                    operation(mode)
            with self.assertRaises(ValueError):
                graph.connected("a", "b", mode)
        with self.assertRaises(TypeError):
            graph.connected(None, "b", "road")  # pyright: ignore[reportArgumentType] - intentional runtime validation


if __name__ == "__main__":
    unittest.main()
