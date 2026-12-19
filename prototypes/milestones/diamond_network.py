"""Versioned, original diamond schematic using directed catalog lanes.

Tick costs and storage are illustrative, not a calibrated road model. The
freeway crosses the surface street at a separate level without a junction.
"""

from dataclasses import dataclass

from path_rules import Link, Network
from sim_identity import creation, entity_id
from street_catalog import Part

MOVEMENTS = tuple(
    (origin, destination)
    for origin, destinations in (("W", "NSE"), ("E", "NSW"), ("N", "EWS"), ("S", "EWN"))
    for destination in destinations
)
_ROWS = (
    ("eb_inner", "W", "F", 9, 4),
    ("eb_outer", "W", "F", 9, 4),
    ("eb_main", "F", "G", 10, 4),
    ("eb_out", "G", "E", 8, 4),
    ("eb_off", "F", "B", 5, 3),
    ("eb_on", "B", "G", 5, 3),
    ("wb_inner", "E", "H", 9, 4),
    ("wb_outer", "E", "H", 9, 4),
    ("wb_main", "H", "J", 10, 4),
    ("wb_out", "J", "W", 8, 4),
    ("wb_off", "H", "A", 5, 3),
    ("wb_on", "A", "J", 5, 3),
    ("n_in", "N", "A", 8, 4),
    ("n_out", "A", "N", 8, 4),
    ("s_in", "S", "B", 8, 4),
    ("s_out", "B", "S", 8, 4),
    ("ab", "A", "B", 8, 4),
    ("ba", "B", "A", 8, 4),
    ("next_exit", "G", "N", 26, 4),
)
_MOVES = (
    ("eb_inner", ("eb_main",)),
    ("eb_outer", ("eb_off",)),
    ("eb_main", ("eb_out", "next_exit")),
    ("eb_off", ("ba", "s_out")),
    ("eb_on", ("eb_out",)),
    ("wb_inner", ("wb_main",)),
    ("wb_outer", ("wb_off",)),
    ("wb_main", ("wb_out",)),
    ("wb_off", ("ab", "n_out")),
    ("wb_on", ("wb_out",)),
    ("n_in", ("ab", "wb_on")),
    ("s_in", ("ba", "eb_on")),
    ("ab", ("s_out", "eb_on")),
    ("ba", ("n_out", "wb_on")),
)


@dataclass(frozen=True)
class Diamond:
    """Bounded immutable catalog item; edits create a separate saved version."""

    version: int = 1
    missing: str | None = None

    def __post_init__(self) -> None:
        if (self.version, self.missing) not in ((1, None), (2, "eb_off")):
            raise ValueError("Only stock v1 and missing eastbound off-ramp v2 exist")

    @property
    def id(self) -> str:
        return entity_id(0, "interchange", ("diamond", self.version), world="diamond")

    def without_ramp(self, key: str) -> Diamond:
        if key != "eb_off":
            raise ValueError("This study supports removing eb_off only")
        return Diamond(2, key)

    def level(self, key: str) -> int:
        if key not in ("W", "E", "N", "S", "F", "G", "H", "J", "A", "B"):
            raise ValueError("Unknown diamond node")
        return int(key in ("W", "E", "F", "G", "H", "J"))

    def network(self) -> Network:
        links = {
            key: Link(key, start, end, ticks, capacity)
            for key, start, end, ticks, capacity in _ROWS
            if key != self.missing
        }
        moves = {
            key: tuple(target for target in targets if target in links)
            for key, targets in _MOVES
            if key in links
        }
        return Network(links, moves)

    @property
    def parts(self) -> tuple[Part, ...]:
        def direction(link: Link) -> str:
            if link.key.startswith("eb"):
                return "east"
            if link.key.startswith("wb"):
                return "west"
            return "south" if link.key in ("n_in", "s_out", "ab") else "north"

        return tuple(
            Part(key, "travel", 3.5, direction(link), "all")
            for key, link in self.network().links.items()
        )

    def route(self, origin: str, destination: str) -> tuple[str, ...] | None:
        if (origin, destination) not in MOVEMENTS:
            raise ValueError("Expected one of twelve non-U-turn cardinal movements")
        network = self.network()
        paths = [
            path
            for entry in network.links.values()
            if entry.start == origin
            for exit_link in network.links.values()
            if exit_link.end == destination
            if (path := network.route(entry.key, exit_link.key)) is not None
        ]
        return min(
            paths,
            key=lambda path: (sum(network.links[key].ticks for key in path), path),
            default=None,
        )

    def snapshot(self) -> dict:
        network = self.network()
        parts = {part.key: part for part in self.parts}
        return {
            "id": self.id,
            "version": self.version,
            "layout": "diamond",
            "missing": self.missing,
            "plugins": [],
            "junctions": [
                {
                    **creation(0, "junction", key, created_tick=0, world="diamond"),
                    "key": key,
                    "level": self.level(key),
                    "signal": key in ("A", "B"),
                }
                for key in sorted(
                    {
                        n
                        for link in network.links.values()
                        for n in (link.start, link.end)
                    }
                )
            ],
            "links": [
                {
                    "id": link.id,
                    "created_tick": 0,
                    "created_substep": 0,
                    "key": key,
                    "start": link.start,
                    "end": link.end,
                    "levels": [self.level(link.start), self.level(link.end)],
                    "ticks": link.ticks,
                    "capacity": link.capacity,
                    "lane": link.lane,
                    "part": {
                        "id": parts[key].id,
                        "created_tick": 0,
                        "created_substep": 0,
                        "key": key,
                        "kind": "travel",
                        "width": parts[key].width,
                        "direction": parts[key].direction,
                        "access": "all",
                    },
                }
                for key, link in network.links.items()
            ],
            "moves": {key: list(targets) for key, targets in network.moves.items()},
        }


STOCK = Diamond()
