"""Oakland approach v002, using agency cross sections, schematic lane pairings.

See ../../docs/oakland-connections.md and ../../CREDITS.md for BATA's 20/16/5
stations and Alameda CTC's 5/8 and right-side I-580 departure. No survey data.
"""

from collections import Counter
from copy import deepcopy
from itertools import pairwise

import shore_inventory
from path_rules import Network
from shore_graph import LOWER, Section, ShoreGraph, label, through
from sim_identity import creation
from twoway_flow import DECK_END, Corridor

# Top to bottom on screen. The top row is driver RIGHT westbound.
# These are illustrative paths through the cross sections, not signing or
# HOV permissions. Three outside rows begin at the plaza as boundary inputs.
BYPASS = "west.plaza.20"
RIGHT_PRIORITY = frozenset((BYPASS, "west.plaza.19"))
LEFT_PRIORITY = frozenset(("west.plaza.1", "west.plaza.2"))
BOUNDARY_ROADS = {
    "west.plaza.1": "I-880",
    "west.plaza.18": "I-880 / W Grand",
    "west.plaza.19": "I-880 / W Grand",
}
FEED = (0, 0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 5, 5, 6, 6, 6, 0)
METER = (1, 2, 3, 3, 4, 5, 5, 6, 7, 7, 8, 9, 10, 11, 11, 12, 13, 14, 15, 16)
WEST_DECK = (1, 1, 1, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 5, 5)
EAST_DECK = (1, 2, 3, 4, 4, 5, 5, 5)
EAST = "east"
WEST = "west"


def damaged_copy(graph):
    """Remove one entry, add one unsupported exit and invent a vertical turn."""
    altered = Network(graph.links, graph.moves)
    del altered.moves["west.oakland.ramp.2"]
    altered.moves["east.split.2"] += ("east.oakland.ramp.2",)
    altered.moves["east.deck.D3"] += (LOWER,)
    return altered


def name(key):
    group = {
        "fan": "Fan",
        "split": "E approach",
        "plaza": "Plaza",
        "meter": "Meter",
        "gain": "E gain",
        "branch": "I-880",
    }
    _, kind, number = key.split(".", 2)
    return f"{group[kind]} {number}" if kind in group else label(key)


def curve(*anchors):
    """Sample monotone lateral shifts, with level ends at every station."""
    points = [anchors[0]]
    for (x, y), (u, v) in pairwise(anchors):
        count = 1 if y == v else 20
        for i in range(1, count + 1):
            t = i / count
            points.append(
                (round(x + (u - x) * t, 6), round(y + (v - y) * t * t * (3 - 2 * t), 6))
            )
    return tuple(points)


def outer(direction, n):
    return (
        through(direction, n, "oakland")
        if n <= 3
        else f"{direction}.oakland.ramp.{n - 3}"
    )


class Shore(ShoreGraph):
    """Use the bounded inventory's physical lanes and supersede its direct joins."""

    def __init__(self, seed=42):
        self.seed = seed
        self.side = "oakland"
        self.world = "oakland-connections-v002"
        self.atlas = shore_inventory.inventory()
        self.links: dict[str, Section] = {}
        self.boundaries = {}
        self.movements = {}
        self.paths = []
        corridor = Corridor(seed)
        self._deck(corridor)
        self._east(corridor)
        self._west(corridor)
        self._boundaries()
        moves = {}
        for path in self.paths:
            for pair in pairwise(path):
                if pair in self.movements:
                    continue
                self.movements[pair] = self._id("movement", pair)
                a, b = pair
                moves[a] = (*moves.get(a, ()), b)
        self.graph = Network(dict(self.links.items()), moves)
        self.require_coverage()
        self.routes = [self._path_record(i, path) for i, path in enumerate(self.paths)]
        keys = [outer(d, n) for d in (EAST, WEST) for n in (4, 5, 6)]
        keys.extend(f"{d}.deck.D{n}" for d in (EAST, WEST) for n in range(1, 6))
        self.connections = [self._selector(i, k) for i, k in enumerate(keys)]

    def _id(self, kind, key):
        return creation(self.seed, kind, key, created_tick=0, world=self.world)["id"]

    def _add(self, key, start, end, role, *anchors, identity=None):
        direction = key.partition(".")[0]
        self.links[key] = Section(
            key,
            start,
            end,
            1,
            1,
            identity=identity or self._id("lane", key),
            direction=direction,
            role=role,
            points=curve(*anchors),
        )
        return key

    def _deck(self, corridor):
        for d, base in ((EAST, 72), (WEST, 240)):
            for n in range(1, 6):
                lane = corridor.lanes[d, "deck", n]
                y = base + lane["y"]
                self._add(
                    lane["deck_key"],
                    d + ".entry",
                    d + ".exit",
                    "deck",
                    (lane["start"], y),
                    (lane["end"], y),
                    identity=lane["id"],
                )

    def _outer(self, corridor, d, n, *points):
        key = outer(d, n)
        role = "receiving" if d == EAST else "approach"
        if n > 3:
            identity = next(lane.id for lane in self.atlas.lanes if lane.key == key)
            role = "ramp"
        else:
            identity = corridor.lanes[d, role, n]["id"]
        a, b = (
            (d + ".fork", key + ".end")
            if d == EAST
            else (key + ".start", d + ".landing")
        )
        return self._add(key, a, b, role, *points, identity=identity)

    def _east(self, corridor):
        for n, lane in enumerate(EAST_DECK, 1):
            deck = f"east.deck.D{lane}"
            y = (n - 1) * 24
            gain = self._add(
                f"east.gain.{n}",
                "east.exit",
                "east.plaza",
                "gain",
                self.links[deck].points[-1],
                (1500, y),
                (1600, y),
            )
            branch_y = y if n <= 6 else y + 48
            split = self._add(
                f"east.split.{n}",
                "east.plaza",
                "east.fork",
                "split",
                (1600, y),
                (1750, branch_y),
                (1820, branch_y),
            )
            if n > 6:
                end = self._add(
                    f"east.branch.{n - 6}",
                    "east.fork",
                    "east.880",
                    "branch",
                    (1820, branch_y),
                    (2150, branch_y),
                )
            else:
                dest = y if n <= 3 else y + 24
                end = self._outer(
                    corridor, EAST, n, (1820, y), (2050, dest), (2150, dest)
                )
            self.paths.append((deck, gain, split, end))

    def _west(self, corridor):
        for n in range(1, 7):
            y = (384 if n <= 3 else 600) + ((n - 1) % 3) * 24
            self._outer(corridor, WEST, n, (2150, y), (2050, y))
            self._add(
                f"west.fan.{n}",
                "west.landing",
                "west.spread",
                "fan",
                (2050, y),
                (1990, y),
            )
        for m, lane in enumerate(WEST_DECK, 1):
            y = 336 + (m - 1) * 24
            self._add(
                f"west.meter.{m}",
                "west.signals",
                "west.entry",
                "meter",
                (1600, y),
                (1500, y),
                (DECK_END, 240 + (lane - 1) * 24),
            )
        for row, (feed, m) in enumerate(zip(FEED, METER, strict=True)):
            y = 288 + row * 24
            prefix = ()
            starts = ()
            if row == 0:
                # The I-80 bypass peels off before the general lane spread.
                # Its other upstream sources are outside this corridor.
                prefix = (outer(WEST, 1),)
                starts = (self.links[prefix[0]].points[-1],)
            elif feed:
                fan = f"west.fan.{feed}"
                prefix = (outer(WEST, feed), fan)
                starts = (self.links[fan].points[-1],)
            meter = f"west.meter.{m}"
            plaza = self._add(
                f"west.plaza.{20 - row}",
                "west.landing"
                if row == 0
                else ("west.spread" if feed else "west.boundary"),
                "west.signals",
                "bypass" if row in (0, 1, 18, 19) else "plaza",
                *starts,
                (1820, y),
                (1750, y),
                self.links[meter].points[0],
            )
            self.paths.append((*prefix, plaza, meter, f"west.deck.D{WEST_DECK[m - 1]}"))

    def route(self, pair):
        # Several plaza paths can reach the same deck lane. Preserve the
        # requested waypoints instead of silently choosing the first alternative.
        path = tuple(pair)
        if path not in self.paths or not self.graph.legal(path):
            raise ValueError("Unavailable Oakland path")
        sections = tuple(self.links[k] for k in path)
        if any(a.points[-1] != b.points[0] for a, b in pairwise(sections)):
            raise ValueError("Discontinuous lane geometry")
        return sections

    def _path_record(self, index, path):
        sections = self.route(path)
        inbound = sections[0].direction == WEST
        end, deck = (
            (sections[0], sections[-1]) if inbound else (sections[-1], sections[0])
        )
        ramp = int(end.key[-1]) if end.role == "ramp" else None
        road = BOUNDARY_ROADS.get(
            end.key, {"branch": "I-880", "ramp": "I-580"}.get(end.role, "I-80")
        )
        return {
            "index": index,
            "direction": deck.direction,
            "lane": int(deck.key[-1]),
            "road": road,
            "bypass_path": bool((LEFT_PRIORITY | RIGHT_PRIORITY).intersection(path)),
            "ramp": ramp,
            "path": list(path),
            "estimated": True,
            "points": [list(sections[0].points[0])]
            + [list(p) for s in sections for p in s.points[1:]],
            **creation(self.seed, "movement", path, created_tick=0, world=self.world),
        }

    def _selector(self, index, key):
        routes = [r for r in self.routes if key in r["path"]]
        lane = self.links[key]
        return {
            "index": index,
            "label": label(key),
            "direction": lane.direction,
            "id": lane.id,
            "lane": int(key[-1]) if lane.role == "deck" else None,
            "ramp": int(key[-1]) if lane.role == "ramp" else None,
            "routes": [r["index"] for r in routes],
            "estimated": True,
        }

    def audit(self, graph):
        def describe(pair):
            return " → ".join(map(name, pair))

        pending = Counter(self.movements.keys())
        extra = []
        illegal = []
        for a, targets in sorted(graph.moves.items()):
            for b in sorted(targets):
                pair = a, b
                if (
                    LOWER in pair
                    or not graph.legal(pair)
                    or graph.links[a].direction != graph.links[b].direction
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
            "uncertain": [describe(path) for path in self.paths],
        }

    def layout(self):
        return {
            **super().layout(),
            "routes": deepcopy(self.routes),
            "movements": [
                {
                    "id": v,
                    "source": a,
                    "target": b,
                    "created_tick": 0,
                    "created_substep": 0,
                }
                for (a, b), v in self.movements.items()
            ],
        }
