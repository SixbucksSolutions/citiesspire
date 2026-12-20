"""Directed approach, deck and connector sections for the two shore studies.

Reuses the #0064 inventory, #0065 corridor IDs and the existing path router.
A connector and a through lane may join the same deck lane. Drawing a
crossing never creates a turn. All attachment geometry is schematic.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from itertools import pairwise
from math import dist

import shore_inventory
from path_rules import Link, Network
from sim_identity import creation
from twoway_flow import DECK_END, DECK_START, DIRECTIONS, Corridor

LOWER = "surface.crossing.1"
ESSEX = "east.sf.ramp.1"
FREMONT = "west.sf.ramp.1"


def entering(side, direction):
    return (side == "sf") == (direction == "east")


def through(direction, n, side="sf"):
    leg = "approach" if entering(side, direction) else "receiving"
    return f"{direction}.{side}.{leg}.{n}"


def label(key):
    names = {ESSEX: "Essex", FREMONT: "Fremont/Folsom", LOWER: "lower road"}
    if key in names:
        return names[key]
    if ".oakland.ramp." in key:
        role = "Exit" if key.startswith("east.") else "Entry"
        return f"{role} {key.rsplit('.', 1)[1]}"
    if ".deck." in key or ".approach." in key or ".receiving." in key:
        return f"L_{key[0].upper()}{key[-1]}"
    return key


def ramp_points(edge, end_x, end_y, inbound):
    """Connect an outer boundary to the deck with level end tangents."""
    x, y = edge
    # Sample outside to deck. Each pair of parallel connectors has the
    # same offsets and curve profile, preserving lane order.
    points = []
    for i in range(21):
        u = i / 20
        blend = u * u * (3 - 2 * u)
        points.append(
            (end_x + (x - end_x) * i // 20, round(end_y + (y - end_y) * blend, 6))
        )
    return tuple(points if inbound else reversed(points))


@dataclass(frozen=True)
class Section(Link):
    """One oriented strip. Each graph link itself contains a single lane."""

    identity: str = ""
    direction: str = ""
    role: str = ""
    points: tuple[tuple[float, float], ...] = ()

    @property
    def id(self):
        return self.identity

    @property
    def length(self):
        return sum(dist(a, b) for a, b in pairwise(self.points))

    def record(self):
        return {
            "key": self.key,
            "start": self.start,
            "end": self.end,
            "direction": self.direction,
            "role": self.role,
            "id": self.id,
            "created_tick": 0,
            "created_substep": 0,
            "points": [list(x) for x in self.points],
            "length": round(self.length, 7),
        }


def expected(atlas, side="sf"):
    """Reference movements independent of the live adjacency table."""
    pairs = []
    for movement in atlas.movements:
        if movement.status != "absent" and any(
            f".{side}." in k for k in (movement.from_lane, movement.to_lane)
        ):
            pairs.append((movement.from_lane, movement.to_lane))
    for item in atlas.lanes:
        if item.role == "deck":
            city = through(item.direction, int(item.slot[1:]), side)
            pairs.append(
                (city, item.key) if entering(side, item.direction) else (item.key, city)
            )
    return tuple(pairs)


def describe(pair):
    return " → ".join(map(label, pair))


def audit(graph, atlas, side="sf"):
    """Show missing commitments, unexpected joins and prohibited movements separately."""
    required = expected(atlas, side)
    pending = Counter(required)
    extra = []
    illegal = []
    for source, targets in sorted(graph.moves.items()):
        for target in sorted(targets):
            pair = source, target
            if (
                LOWER in pair
                or not graph.legal(pair)
                or graph.links[source].direction != graph.links[target].direction
            ):
                illegal.append(describe(pair))
            elif pending[pair]:
                pending[pair] -= 1
            else:
                extra.append(describe(pair))
    return {
        "missing": [describe(pair) for pair in pending.elements()],
        "extra": extra,
        "illegal": illegal,
        "uncertain": [describe(pair) for pair in required],
    }


class ShoreGraph:
    def __init__(self, seed, side):
        self.side = side
        self.world = f"{side}-connections-v001"
        self.atlas = shore_inventory.inventory()
        corridor = Corridor(seed)
        self.links: dict[str, Section] = {}
        self.movements = {}
        self.boundaries = {}
        self._through_lanes(corridor, seed)
        self._ramps(corridor)
        self._boundaries()
        moves = {}
        for left, right in self.movements:
            moves[left] = (*moves.get(left, ()), right)
        self.graph = Network(dict(self.links.items()), moves)
        self.require_coverage()
        self.connections = [
            self.connection(i, pair)
            for i, pair in enumerate(expected(self.atlas, self.side))
        ]

    def _through_lanes(self, corridor, seed):
        for direction in DIRECTIONS:
            inbound = entering(self.side, direction)
            for n in range(1, 6):
                deck = corridor.lanes[direction, "deck", n]
                city = corridor.lanes[
                    direction, "approach" if inbound else "receiving", n
                ]
                if deck["deck_id"] != city["deck_id"]:
                    raise ValueError("Through lane changes deck")
                y = (72 if direction == "east" else 240) + deck["y"]
                dkey = deck["deck_key"]
                ckey = through(direction, n, self.side)
                entry = f"{direction}.entry"
                exit_node = f"{direction}.exit"
                street = f"{ckey}.outside"
                for key, link, start, end in (
                    (dkey, deck, entry, exit_node),
                    (
                        ckey,
                        city,
                        street if inbound else exit_node,
                        entry if inbound else street,
                    ),
                ):
                    self.links[key] = Section(
                        key,
                        start,
                        end,
                        1,
                        1,
                        identity=link["id"],
                        direction=direction,
                        role=link["key"],
                        points=((link["start"], y), (link["end"], y)),
                    )
                pair = (ckey, dkey) if inbound else (dkey, ckey)
                self.movements[pair] = creation(
                    seed, "movement", pair, created_tick=0, world=self.world
                )["id"]

    def _ramps(self, corridor):
        for a in corridor.attachments:
            if a["shore"] != self.side:
                continue
            source = next(item for item in self.atlas.lanes if item.id == a["ramp_id"])
            deck = corridor.lanes[a["direction"], "deck", a["lane"]]
            inbound = entering(self.side, a["direction"])
            if (
                a["lane_id"] != deck["id"]
                or a["station"] != (DECK_START if self.side == "sf" else DECK_END)
                or (a["role"] == "entry") != inbound
            ):
                raise ValueError("Ramp is attached to the wrong deck")
            dkey = deck["deck_key"]
            edge = self.links[dkey].points[0 if inbound else -1]
            self.links[source.key] = Section(
                source.key,
                source.start,
                source.end,
                1,
                1,
                identity=source.id,
                direction=a["direction"],
                role="ramp",
                points=self.ramp(a, edge, inbound),
            )
            pair = (source.key, dkey) if inbound else (dkey, source.key)
            self.movements[pair] = a["id"]

    def ramp(self, attachment, edge, inbound):
        raise NotImplementedError

    def _boundaries(self):
        opposite = "oakland" if self.side == "sf" else "sf"
        remote = "Oakland" if opposite == "oakland" else "San Francisco"
        local = "SF" if self.side == "sf" else "Oakland"
        for lane in self.atlas.lanes:
            if lane.key in self.links:
                self.boundaries[lane.key] = {
                    "source_id": lane.id,
                    "lane_id": self.links[lane.key].id,
                    "boundary": f"{remote} deck edge"
                    if lane.role == "deck"
                    else ("SF street" if self.side == "sf" else "I-580 connector"),
                }
            elif lane.shore == opposite or lane.key == LOWER:
                self.boundaries[lane.key] = {
                    "source_id": lane.id,
                    "boundary": f"outside {local} study at {remote}"
                    if lane.shore == opposite
                    else "grade separated, no access",
                }
            else:
                raise ValueError("Unmapped inventory lane")

    def audit(self, graph):
        return audit(graph, self.atlas, self.side)

    def require_coverage(self):
        report = self.audit(self.graph)
        if any(report[k] for k in ("missing", "extra", "illegal")):
            raise ValueError("Shore coverage failed")
        ids = [section.id for section in self.links.values()]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate lane identity")

    def route(self, pair) -> tuple[Section, ...]:
        source, target = pair
        path = self.graph.route(source, target)
        if path is None or path != pair or pair not in self.movements:
            raise ValueError("Movement absent or outside the declared inventory")
        left, right = (self.links[k] for k in path)
        if left.points[-1] != right.points[0]:
            raise ValueError("Discontinuous lane geometry")
        return left, right

    def connection(self, index, pair):
        left, right = self.route(pair)
        name = label(right.key if right.role == "ramp" else left.key)
        return {
            "index": index,
            "label": name,
            "direction": left.direction,
            "source": left.key,
            "target": right.key,
            "id": self.movements[pair],
            "created_tick": 0,
            "created_substep": 0,
            "points": [list(p) for p in left.points + right.points[1:]],
            "estimated": True,
        }

    def layout(self):
        return {
            "inventory": self.atlas.version,
            "sections": [link.record() for link in self.links.values()],
            "source_boundaries": deepcopy(self.boundaries),
            "connections": deepcopy(self.connections),
        }
