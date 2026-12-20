"""San Francisco connections on the two-way deck, in schematic units.

Uses the independent #0064 inventory and #0065 through-lane IDs. Caltrans
confirms ramp function, not lane assignment. See ../../docs/sf-connections.md
and ../../CREDITS.md. No external map coordinates or linework are inputs.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from itertools import pairwise
from math import dist

import shore_inventory
from path_rules import Link, Network
from sim_identity import creation
from twoway_flow import DECK_START, DIRECTIONS, Corridor

WORLD = "sf-connections-v001"
LOWER = "surface.crossing.1"
ESSEX = "east.sf.ramp.1"
FREMONT = "west.sf.ramp.1"


def through(direction, n):
    leg = "approach" if direction == "east" else "receiving"
    return f"{direction}.sf.{leg}.{n}"


def label(key):
    names = {ESSEX: "Essex", FREMONT: "Fremont/Folsom", LOWER: "lower road"}
    if key in names:
        return names[key]
    if ".deck." in key or ".sf.approach." in key or ".sf.receiving." in key:
        return f"L_{key[0].upper()}{key[-1]}"
    return key


def ramp(direction, target_y):
    """Grade-separated schematic approach. Intersections require graph edges."""
    origin = 0 if direction == "east" else 408
    points = []
    for i in range(21):
        u = i / 20
        blend = u * u * (3 - 2 * u)
        points.append(
            (DECK_START * i // 20, round(origin + (target_y - origin) * blend, 6))
        )
    return tuple(points if direction == "east" else reversed(points))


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


def expected(atlas):
    """Reference movements independent of the live adjacency table."""
    pairs = []
    for movement in atlas.movements:
        if movement.status != "absent" and any(
            ".sf." in k for k in (movement.from_lane, movement.to_lane)
        ):
            pairs.append((movement.from_lane, movement.to_lane))
    for item in atlas.lanes:
        if item.role == "deck":
            city = through(item.direction, int(item.slot[1:]))
            pairs.append(
                (city, item.key) if item.direction == "east" else (item.key, city)
            )
    return tuple(pairs)


def describe(pair):
    return " → ".join(map(label, pair))


def audit(graph, atlas):
    """Show missing commitments, unexpected joins and prohibited movements separately."""
    required = expected(atlas)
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


def damaged_copy(graph):
    """Negative control only. A failed check must never modify the drivable graph."""
    altered = Network(graph.links, graph.moves)
    del altered.moves[ESSEX]
    source = through("east", 2)
    altered.moves[source] += ("east.deck.D3",)
    altered.moves["west.deck.D3"] += (LOWER,)
    return altered


class Shore:
    def __init__(self, seed=42):
        self.atlas = shore_inventory.inventory()
        corridor = Corridor(seed)
        self.links: dict[str, Section] = {}
        self.movements = {}
        self.boundaries = {}
        for direction in DIRECTIONS:
            east = direction == "east"
            for n in range(1, 6):
                deck = corridor.lanes[direction, "deck", n]
                city = corridor.lanes[direction, "approach" if east else "receiving", n]
                if deck["deck_id"] != city["deck_id"]:
                    raise ValueError("Through lane changes deck")
                y = (72 if east else 240) + deck["y"]
                dkey = deck["deck_key"]
                ckey = through(direction, n)
                join = f"{direction}.entry" if east else f"{direction}.exit"
                far = f"{direction}.exit" if east else f"{direction}.entry"
                street = f"{ckey}.outside"
                for key, role, link, start, end in (
                    (dkey, "deck", deck, join if east else far, far if east else join),
                    (
                        ckey,
                        city["key"],
                        city,
                        street if east else join,
                        join if east else street,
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
                        role=role,
                        points=((link["start"], y), (link["end"], y)),
                    )
                pair = (ckey, dkey) if east else (dkey, ckey)
                self.movements[pair] = creation(
                    seed, "movement", pair, created_tick=0, world=WORLD
                )["id"]

        for a in corridor.attachments:
            if a["shore"] != "sf":
                continue
            source = next(item for item in self.atlas.lanes if item.id == a["ramp_id"])
            deck = corridor.lanes[a["direction"], "deck", a["lane"]]
            if a["lane_id"] != deck["id"] or a["station"] != DECK_START:
                raise ValueError("Ramp is attached to the wrong deck")
            dkey = deck["deck_key"]
            entering = a["role"] == "entry"
            edge = self.links[dkey].points[0 if entering else -1]
            self.links[source.key] = Section(
                source.key,
                source.start,
                source.end,
                1,
                1,
                identity=source.id,
                direction=a["direction"],
                role="ramp",
                points=ramp(a["direction"], edge[1]),
            )
            pair = (source.key, dkey) if entering else (dkey, source.key)
            self.movements[pair] = a["id"]

        for lane in self.atlas.lanes:
            if lane.key in self.links:
                self.boundaries[lane.key] = {
                    "source_id": lane.id,
                    "lane_id": self.links[lane.key].id,
                    "boundary": "Oakland deck edge"
                    if lane.role == "deck"
                    else "SF street",
                }
            elif lane.shore == "oakland" or lane.key == LOWER:
                self.boundaries[lane.key] = {
                    "source_id": lane.id,
                    "boundary": "outside SF study at Oakland"
                    if lane.shore == "oakland"
                    else "grade separated, no access",
                }
            else:
                raise ValueError("Unmapped inventory lane")
        moves = {}
        for left, right in self.movements:
            moves[left] = (*moves.get(left, ()), right)
        self.graph = Network(dict(self.links.items()), moves)
        self.require_coverage()
        self.connections = [
            self.connection(i, pair) for i, pair in enumerate(expected(self.atlas))
        ]

    def require_coverage(self):
        report = audit(self.graph, self.atlas)
        if any(report[k] for k in ("missing", "extra", "illegal")):
            raise ValueError("San Francisco coverage failed")
        ids = [section.id for section in self.links.values()]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate lane identity")

    def route(self, pair):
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
        name = (
            "Essex entry"
            if left.key == ESSEX
            else "Fremont exit"
            if right.key == FREMONT
            else label(left.key)
        )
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
