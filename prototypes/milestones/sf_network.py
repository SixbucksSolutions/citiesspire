"""San Francisco definitions for the shared shore graph. See ../../docs/sf-connections.md."""

from path_rules import Network
from shore_graph import ESSEX, FREMONT, LOWER, ShoreGraph, audit, ramp_points, through

__all__ = ["ESSEX", "FREMONT", "LOWER", "Shore", "audit", "damaged_copy", "through"]

PROBES = (0, 1)
CLEAR_STOP = "street"


def damaged_copy(graph):
    """Negative control only. A failed check must never modify the drivable graph."""
    altered = Network(graph.links, graph.moves)
    del altered.moves[ESSEX]
    source = through("east", 2)
    altered.moves[source] += ("east.deck.D3",)
    altered.moves["west.deck.D3"] += (LOWER,)
    return altered


class Shore(ShoreGraph):
    def __init__(self, seed=42):
        super().__init__(seed, "sf")

    def ramp(self, attachment, edge, inbound):
        return ramp_points(edge, 0, 0 if inbound else 408, inbound)

    def connection(self, index, pair):
        row = super().connection(index, pair)
        if row["source"] == ESSEX:
            row["label"] = "Essex entry"
        elif row["target"] == FREMONT:
            row["label"] = "Fremont exit"
        return row
