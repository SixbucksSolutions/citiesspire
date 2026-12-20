"""Oakland end of the bounded bridge, with six estimated I-580 movements.

Caltrans MacArthur Maze study §1.4.1 supports three lanes per connector.
See ../../docs/oakland-connections.md and ../../CREDITS.md. Scope stops at
the I-580 connector boundary. No plaza fan or map-derived geometry.
"""

from path_rules import Network
from shore_graph import LOWER, ShoreGraph, ramp_points
from twoway_flow import LANE_SPACING, LENGTH

PROBES = (1, 4)
CLEAR_STOP = "plaza"


def damaged_copy(graph):
    """Remove one entry, add one unsupported exit and invent a vertical turn."""
    altered = Network(graph.links, graph.moves)
    del altered.moves["west.oakland.ramp.2"]
    altered.moves["east.deck.D2"] += ("east.oakland.ramp.2",)
    altered.moves["east.deck.D3"] += (LOWER,)
    return altered


class Shore(ShoreGraph):
    def __init__(self, seed=42):
        super().__init__(seed, "oakland")

    def ramp(self, attachment, edge, inbound):
        offset = (attachment["ramp"] - 1) * LANE_SPACING
        return ramp_points(edge, LENGTH, (384 if inbound else -24) + offset, inbound)

    def connection(self, index, pair):
        row = super().connection(index, pair)
        left, right = (self.links[k] for k in pair)
        deck = left if left.role == "deck" else right
        connector = right if left is deck else left
        row.update(
            join=list(left.points[-1]),
            lane=int(deck.key.rsplit("D", 1)[1]),
            ramp=int(connector.key.rsplit(".", 1)[1])
            if connector.role == "ramp"
            else None,
        )
        return row
