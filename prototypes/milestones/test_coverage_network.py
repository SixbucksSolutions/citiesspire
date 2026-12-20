"""Contract checks for the bounded synthetic corridor composition."""

import json
import unittest
from itertools import pairwise

import oakland_network
import sf_network
from coverage_network import Corridor, parts, prescribed_pairs
from shore_graph import LOWER


class CoverageTests(unittest.TestCase):
    def test_complete_paths_and_connected_geometry(self):
        corridor = Corridor()
        self.assertEqual((len(corridor.links), len(corridor.paths)), (87, 37))
        for path in corridor.paths:
            self.assertTrue(corridor.graph.legal(path), path)
            self.assertIn(path[0], corridor.sources)
            self.assertIn(path[-1], corridor.sinks)
            for a, b in pairwise(path):
                self.assertEqual(
                    corridor.links[a].points[-1], corridor.links[b].points[0]
                )
        self.assertEqual(
            set(prescribed_pairs()),
            {(a, b) for a, targets in corridor.graph.moves.items() for b in targets},
        )

    def test_preserved_ids_and_split_provenance(self):
        corridor = Corridor()
        accepted = sf_network.Shore().links | oakland_network.Shore().links
        for key, section in corridor.links.items():
            if key in accepted:
                self.assertEqual(section.id, accepted[key].id)
        for direction in ("east", "west"):
            for n in range(1, 6):
                for key in parts(direction, n):
                    self.assertEqual(
                        corridor.parents[key]["id"],
                        accepted[f"{direction}.deck.D{n}"].id,
                    )
        self.assertEqual(len({s.id for s in corridor.links.values()}), 87)

    def test_boundaries_and_forbidden_turns(self):
        corridor = Corridor()
        self.assertNotIn(LOWER, corridor.graph.moves)
        for targets in corridor.graph.moves.values():
            self.assertNotIn(LOWER, targets)
        for direction in ("east", "west"):
            self.assertFalse(
                corridor.graph.legal(
                    (f"{direction}.ybi.exit", f"{direction}.ybi.entry")
                )
            )
            for n in range(1, 6):
                for other in range(1, 6):
                    if n != other:
                        self.assertFalse(
                            corridor.graph.legal(
                                (parts(direction, n)[0], parts(direction, other)[1])
                            )
                        )
        self.assertFalse(any(".plaza." in key for key in corridor.links))
        self.assertEqual(len(corridor.sources), 24)
        self.assertEqual(len(corridor.sinks), 16)

    def test_directional_geometry(self):
        corridor = Corridor()
        for section in corridor.links.values():
            if section.direction not in ("east", "west"):
                continue
            sign = 1 if section.direction == "east" else -1
            self.assertTrue(
                all(sign * (b[0] - a[0]) >= 0 for a, b in pairwise(section.points)),
                section.key,
            )
        self.assertEqual(
            len(corridor.movements), sum(map(len, corridor.graph.moves.values()))
        )

    def test_layout_portability_and_repeatability(self):
        first = Corridor().layout()
        self.assertEqual(first, json.loads(json.dumps(first, allow_nan=False)))
        self.assertEqual(first, Corridor().layout())
        self.assertNotEqual(first, Corridor(43).layout())
        self.assertTrue(all(item["estimated"] for item in first["links"]))


if __name__ == "__main__":
    unittest.main()
