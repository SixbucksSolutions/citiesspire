"""Project #0070 into the immutable native corridor input, with no traffic results."""

import json

from coverage_audit import inspect
from coverage_network import WORLD, Corridor

SEED = 42


def inventory(graph):
    """Keep logical endpoints, identity, and section lengths at #0070 precision."""
    checked = inspect(graph, graph.graph)
    if not checked["passed"]:
        raise ValueError("The approved gateway graph has changed")
    return {
        "world": WORLD,
        "seed": SEED,
        "estimated": True,
        "scope": "Synthetic SF, YBI and Oakland connectors. No survey validation.",
        "links": {
            k: {
                "id": v.id,
                "start": v.start,
                "end": v.end,
                "length_e7": round(v.record()["length"] * 10_000_000),
            }
            for k, v in graph.links.items()
        },
        "moves": [[a, b] for a, b in sorted(graph.movements)],
        "sources": list(graph.sources),
        "sinks": list(graph.sinks),
    }


def layout(graph):
    return {
        **inventory(graph),
        "paths": [list(path) for path in graph.paths],
        "movements": [graph.movements[pair]["id"] for pair in sorted(graph.movements)],
    }


if __name__ == "__main__":
    print(json.dumps(inventory(Corridor(SEED)), sort_keys=True, indent=2))
