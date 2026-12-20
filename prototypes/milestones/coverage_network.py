"""Bounded synthetic SF–YBI–Oakland coverage network; not a surveyed model.

Accepted shore connectors retain their IDs. Deck subdivision and YBI attachments
are estimates; no island through shortcut or lane changing is introduced.
See ../../docs/corridor-shore-check.md for the coverage experiment.
"""

from dataclasses import replace
from itertools import pairwise

import oakland_network
import sf_network
from path_rules import Network
from shore_graph import ESSEX, FREMONT, LOWER, Section
from sim_identity import creation

WORLD = "corridor-coverage-v001"
DIRECTIONS = ("east", "west")
# Independently prescribed #0067 station pairings, deliberately not imported.
WEST_DECK = (1, 1, 1, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 5, 5, 5)
EAST_DECK = (1, 2, 3, 4, 4, 5, 5, 5)


def parts(direction, lane):
    return tuple(f"{direction}.deck.D{lane}.part.{i}" for i in (1, 2, 3))


def destination(n):
    if n > 6:
        return f"east.branch.{n - 6}"
    return f"east.oakland.receiving.{n}" if n <= 3 else f"east.oakland.ramp.{n - 3}"


def name(key):
    if key == ESSEX:
        return "Essex St"
    if key == FREMONT:
        return "Fremont / Folsom St"
    if key == LOWER:
        return "Lower road (grade separated)"
    direction = key.split(".")[0]
    if ".ybi." in key:
        return "YBI " + key.rsplit(".", 1)[1]
    if ".deck." in key:
        return f"L_{direction[0].upper()}{key.split('.D')[1].split('.')[0]}"
    n = key.rsplit(".", 1)[1]
    if ".meter." in key:
        return f"Meter {n}"
    if ".branch." in key:
        return f"I-880 {n}"
    if ".oakland.ramp." in key:
        return f"I-580 {n}"
    if ".sf." in key or ".receiving." in key:
        return f"I-80 {direction[0].upper()}{n}"
    return oakland_network.name(key)


def prescribed_pairs():
    """Reference inventory pinned independently of live input adjacency."""
    pairs = []
    for d in DIRECTIONS:
        for n in range(1, 6):
            p = parts(d, n)
            pairs.extend(pairwise(p))
            if d == "east":
                pairs.append((f"east.sf.approach.{n}", p[0]))
            else:
                pairs.append((p[-1], f"west.sf.receiving.{n}"))
        lane = 5 if d == "east" else 1
        p = parts(d, lane)
        pairs.extend(((p[0], f"{d}.ybi.exit"), (f"{d}.ybi.entry", p[2])))
    pairs.extend(((ESSEX, parts("east", 3)[0]), (parts("west", 3)[2], FREMONT)))
    for n, lane in enumerate(EAST_DECK, 1):
        pairs.extend(
            (
                (parts("east", lane)[2], f"east.gain.{n}"),
                (f"east.gain.{n}", f"east.split.{n}"),
                (f"east.split.{n}", destination(n)),
            )
        )
    for n, lane in enumerate(WEST_DECK, 1):
        pairs.append((f"west.meter.{n}", parts("west", lane)[0]))
    return tuple(pairs)


class Corridor:
    def __init__(self, seed=42):
        self.seed = seed
        self.links: dict[str, Section] = {}
        self.parents = {}
        sf = sf_network.Shore(seed)
        oak = oakland_network.Shore(seed)
        for source in (sf, oak):
            for key, section in source.links.items():
                if ".deck." in key:
                    continue
                if source is oak and not key.startswith(("east.", "west.meter.")):
                    continue
                self.links[key] = section
        for d in DIRECTIONS:
            xs = (380, 760, 900, 1280) if d == "east" else (1280, 900, 760, 380)
            for n in range(1, 6):
                original = sf.links[f"{d}.deck.D{n}"]
                y = original.points[0][1]
                p = parts(d, n)
                nodes = (
                    original.start,
                    f"{d}.ybi.exit.node",
                    f"{d}.ybi.entry.node",
                    original.end,
                )
                for i, key in enumerate(p):
                    self.links[key] = replace(
                        original,
                        key=key,
                        start=nodes[i],
                        end=nodes[i + 1],
                        identity=self._creation((original.key, "part", i + 1))["id"],
                        points=((xs[i], y), (xs[i + 1], y)),
                    )
                    self.parents[key] = {"key": original.key, "id": original.id}
            p = parts(d, 5 if d == "east" else 1)
            for role, deck, inbound, x in (
                ("exit", p[0], False, xs[1]),
                ("entry", p[2], True, xs[2]),
            ):
                key = f"{d}.ybi.{role}"
                section = self.links[deck]
                edge = section.points[0 if inbound else -1]
                sign = 1 if d == "east" else -1
                outside = (
                    x + sign * (-55 if inbound else 55),
                    210 if d == "east" else 198,
                )
                points = (outside, edge) if inbound else (edge, outside)
                self.links[key] = Section(
                    key,
                    key + ".outside" if inbound else section.end,
                    section.start if inbound else key + ".outside",
                    1,
                    1,
                    identity=self._creation(key)["id"],
                    direction=d,
                    role="ybi " + role,
                    points=oakland_network.curve(*points),
                )
        self.links[LOWER] = Section(
            LOWER,
            "lower.start",
            "lower.end",
            1,
            1,
            identity=next(lane.id for lane in sf.atlas.lanes if lane.key == LOWER),
            direction="surface",
            role="grade separated",
            points=((820, 20), (820, 380)),
        )
        actual = []
        for source in (sf, oak):
            for a, targets in source.graph.moves.items():
                for b in targets:
                    left = parts(a.split(".")[0], int(a[-1]))[2] if ".deck." in a else a
                    right = (
                        parts(b.split(".")[0], int(b[-1]))[0] if ".deck." in b else b
                    )
                    if left in self.links and right in self.links:
                        actual.append((left, right))
        for d in DIRECTIONS:
            for n in range(1, 6):
                actual.extend(pairwise(parts(d, n)))
            p = parts(d, 5 if d == "east" else 1)
            actual.extend(((p[0], f"{d}.ybi.exit"), (f"{d}.ybi.entry", p[2])))
        moves = {}
        for a, b in actual:
            moves[a] = (*moves.get(a, ()), b)
        self.graph = Network(dict(self.links.items()), moves)
        self.movements = {
            (a, b): creation(seed, "movement", (a, b), created_tick=0, world=WORLD)
            for a, b in actual
        }
        self.sources = (
            *(f"east.sf.approach.{n}" for n in range(1, 6)),
            ESSEX,
            "east.ybi.entry",
            *(f"west.meter.{n}" for n in range(1, 17)),
            "west.ybi.entry",
        )
        self.sinks = (
            *(destination(n) for n in range(1, 9)),
            "east.ybi.exit",
            *(f"west.sf.receiving.{n}" for n in range(1, 6)),
            FREMONT,
            "west.ybi.exit",
        )
        expected = {}
        for a, b in prescribed_pairs():
            expected[a] = (*expected.get(a, ()), b)
        reference = Network(dict(self.links.items()), expected)
        self.paths = tuple(
            path
            for source in self.sources
            for sink in self.sinks
            for path in reference.paths(source, sink)
        )

    def _creation(self, key):
        return creation(self.seed, "lane", key, created_tick=0, world=WORLD)

    def layout(self):
        return {
            "world": WORLD,
            "seed": self.seed,
            "estimated": True,
            "scope": "Synthetic shore composition and estimated YBI attachments; no survey validation",
            "links": [
                {
                    **section.record(),
                    "estimated": True,
                    "creation_key": [self.parents[key]["key"], "part", int(key[-1])]
                    if key in self.parents
                    else key,
                    "parent_deck": self.parents.get(key),
                }
                for key, section in self.links.items()
            ],
            "moves": {key: list(value) for key, value in self.graph.moves.items()},
            "movements": [
                {"from": a, "to": b, **record}
                for (a, b), record in self.movements.items()
            ],
            "sources": list(self.sources),
            "sinks": list(self.sinks),
            "paths": [list(path) for path in self.paths],
        }
