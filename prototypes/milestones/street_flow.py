"""Finite lane experiment using the unchanged Two lefts motion model.

Lane assignment is stable slot modulo the sorted eligible lanes per direction,
before admission; it persists through replanning. No junction lane changes are
introduced. Costs and storage are illustrative, not calibrated traffic units.
"""

from dataclasses import dataclass
from typing import Any

import path_flow
from path_rules import LINKS, MOVES, Link, Network, Path
from street_catalog import Street


@dataclass(frozen=True)
class StreetLink(Link):
    """Use the catalog's continuing physical lane identity."""

    identity: str = ""

    @property
    def id(self) -> str:
        return self.identity


def demand(seed: int) -> list[dict[str, Any]]:
    """Preserve original identities and trips, adding east-frontage deliveries."""
    return [
        dict(
            r,
            local=r["kind"] == "truck"
            and r["entry"] == "e_in"
            and r["exit"] == "s_out",
        )
        for r in path_flow.demand(seed)
    ]


def network(street: Street, bypass: bool = True) -> Network:
    """Each travel part is an independent directional finite FIFO link."""
    links = {k: v for k, v in LINKS.items() if k not in ("ab", "ba")}
    groups: dict[str, list[str]] = {"ab": [], "ba": []}
    for lane in street.lanes:
        base = "ab" if lane.direction == "east" else "ba"
        original = LINKS[base]
        links[lane.key] = StreetLink(
            lane.key, original.start, original.end, 4, 3, identity=lane.id
        )
        groups[base].append(lane.key)
    if bypass:
        for base, lanes in groups.items():
            key = base + "_bypass"
            original = LINKS[base]
            links[key] = Link(key, original.start, original.end, 14, 8)
            lanes.append(key)
    moves = {}
    for key, destinations in MOVES.items():
        sources = groups.get(key, [key])
        expanded = tuple(
            dest
            for destination in destinations
            for dest in groups.get(destination, [destination])
        )
        for source in sources:
            moves[source] = expanded
    return Network(links, moves)


def _planner(street: Street, request: dict[str, Any], bypass: bool) -> Network:
    graph = network(street, bypass)
    permitted: set[str] = set()
    for direction in ("east", "west"):
        lanes = sorted(
            lane.key
            for lane in street.lanes
            if lane.direction == direction
            and (request["kind"] != "truck" or lane.access == "all" or request["local"])
        )
        if lanes:
            permitted.add(lanes[request["slot"] % len(lanes)])
    travel_keys = {lane.key for lane in street.lanes}
    graph.links = {
        key: link
        for key, link in graph.links.items()
        if key not in travel_keys or key in permitted
    }
    return graph


def plan(street: Street, request: dict[str, Any], bypass: bool = True) -> Path | None:
    """Preview exactly the per-trip route used by the movement engine."""
    return _planner(street, request, bypass).route(request["entry"], request["exit"])


class Trial(path_flow.Trial):
    """Two lefts signals, reservations and FIFO with per-request access."""

    median_links = ("ab", "ab2", "ba", "ba2", "ab_bypass", "ba_bypass")
    detour_links = ("ab_bypass", "ba_bypass")

    def __init__(self, seed: int, street: Street, *, bypass: bool = True):
        requests = demand(seed)
        planners = {
            request["slot"]: _planner(street, request, bypass) for request in requests
        }

        def route(
            request: dict[str, Any], entry: str, exit_key: str, history: Path
        ) -> Path | None:
            return planners[request["slot"]].route(entry, exit_key, history=history)

        super().__init__(
            seed, network=network(street, bypass), requests=requests, routing_hook=route
        )
