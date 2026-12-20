"""Versioned illustrative shore inventory; no traffic demand or capacity model.

Agency sources establish lane counts and named facilities only. Lane attachments,
geometry, costs, surface crossing and general-car usability are assumptions.
"""

import json
from dataclasses import asdict, dataclass
from typing import Literal

from path_rules import Link, Network
from sim_identity import entity_id

type Status = Literal["sourced", "estimated", "absent"]
VERSION = "shore-inventory-v1"


@dataclass(frozen=True)
class Source:
    key: str
    version: str
    url: str
    facts: str


SOURCES = (
    Source(
        "caltrans-sf",
        "2026-12-08",
        "https://dot.ca.gov/caltrans-near-me/district-4/d4-news/2026-12-08-i80-sfobb-12hr-ramp-lane-closures",
        "Five lanes each direction on bridge; eastbound Essex Street on-ramp; "
        "westbound Fremont/Folsom Street off-ramp.",
    ),
    Source(
        "caltrans-maze",
        "2020-02 section 1.4.1 page 18",
        "https://dot.ca.gov/-/media/dot-media/district-4/documents/"
        "d4-environmental-docs/80-macarthur-maze-vertical-clearance-project/"
        "4k810_pac3compliant-scannedsigpages.pdf#page=18",
        "Three-lane eastbound I-80 to eastbound I-580 connector and three-lane "
        "westbound I-580 to westbound I-80 connector at MacArthur Maze.",
    ),
)


@dataclass(frozen=True)
class Evidence:
    status: Status
    source: str
    source_version: str
    detail: str


@dataclass(frozen=True)
class Lane:
    key: str
    direction: str
    shore: str
    role: str
    slot: str
    name: str
    start: str
    end: str
    evidence: Evidence
    count_evidence: Evidence
    uses: tuple[str, ...] = ("general car (assumed)",)
    uncertainties: tuple[str, ...] = (
        "No inference about freight, restrictions, widths, capacity or geometry.",
        "D1..D5 are diagram slots top to bottom, not agency lane numbering.",
    )
    created_tick: int = 0
    created_substep: int = 0

    @property
    def id(self) -> str:
        return entity_id(0, "road-segment", self.key, world=VERSION)


@dataclass(frozen=True)
class Movement:
    from_lane: str
    to_lane: str
    direction: str
    evidence: Evidence
    created_tick: int = 0
    created_substep: int = 0

    @property
    def status(self) -> Status:
        return self.evidence.status

    @property
    def id(self) -> str:
        return entity_id(0, "movement", (self.from_lane, self.to_lane), world=VERSION)


@dataclass(frozen=True)
class Inventory:
    version: str
    sources: tuple[Source, ...]
    lanes: tuple[Lane, ...]
    movements: tuple[Movement, ...]


def _evidence(status: Status, source: str, detail: str) -> Evidence:
    version = next((s.version for s in SOURCES if s.key == source), VERSION)
    return Evidence(status, source, version, detail)


def inventory() -> Inventory:
    """Return immutable authored topology; no inferred or automatic connections."""
    lanes: list[Lane] = []
    moves: list[Movement] = []
    for direction in ("east", "west"):
        for slot in range(1, 6):
            lanes.append(
                Lane(
                    f"{direction}.deck.D{slot}",
                    direction,
                    "bridge",
                    "deck",
                    f"D{slot}",
                    f"I-80 {direction} diagram D{slot}",
                    f"{direction}.entry",
                    f"{direction}.exit",
                    _evidence(
                        "sourced", "caltrans-sf", "Directional I-80 through lane."
                    ),
                    _evidence(
                        "sourced", "caltrans-sf", "Five directional through lanes."
                    ),
                )
            )
        for shore, count in (("sf", 1), ("oakland", 3)):
            entering = (direction == "east") == (shore == "sf")
            source = "caltrans-sf" if shore == "sf" else "caltrans-maze"
            name = {
                ("east", "sf"): "Essex Street on-ramp",
                ("west", "sf"): "Fremont/Folsom Street off-ramp",
                ("east", "oakland"): "I-80 east to I-580 east exit",
                ("west", "oakland"): "I-580 west to I-80 west entry",
            }[direction, shore]
            for index in range(1, count + 1):
                key = f"{direction}.{shore}.ramp.{index}"
                start = f"{direction}.entry" if entering else f"{direction}.exit"
                end = f"{key}.outside"
                if entering:
                    start, end = end, start
                lanes.append(
                    Lane(
                        key,
                        direction,
                        shore,
                        "ramp",
                        str(index),
                        name,
                        start,
                        end,
                        _evidence(
                            "sourced", source, "Named directional ramp facility."
                        ),
                        _evidence(
                            "estimated" if shore == "sf" else "sourced",
                            "illustration" if shore == "sf" else source,
                            "One placeholder lane; actual count unknown."
                            if shore == "sf"
                            else "Three connector lanes.",
                        ),
                    )
                )
                deck = f"{direction}.deck.D{3 if shore == 'sf' else index + 1}"
                left, right = (key, deck) if entering else (deck, key)
                moves.append(
                    Movement(
                        left,
                        right,
                        direction,
                        _evidence(
                            "estimated",
                            "illustration",
                            "Illustrative attachment only; "
                            "not a surveyed lane connection.",
                        ),
                    )
                )
    lanes.append(
        Lane(
            "surface.crossing.1",
            "surface",
            "synthetic",
            "surface",
            "1",
            "Synthetic grade separated crossing",
            "surface.start",
            "surface.end",
            _evidence(
                "estimated", "illustration", "Synthetic grade separation example."
            ),
            _evidence("estimated", "illustration", "One synthetic surface lane."),
        )
    )
    for direction in ("east", "west"):
        for slot in range(1, 6):
            deck = f"{direction}.deck.D{slot}"
            for left, right in (
                (deck, "surface.crossing.1"),
                ("surface.crossing.1", deck),
            ):
                moves.append(
                    Movement(
                        left,
                        right,
                        direction,
                        _evidence(
                            "absent",
                            "illustration",
                            "Grade separation: no connecting movement.",
                        ),
                    )
                )
    return Inventory(VERSION, SOURCES, tuple(lanes), tuple(moves))


class _ShoreLink(Link):
    @property
    def id(self) -> str:
        return entity_id(0, "road-segment", self.key, world=VERSION)


def build_network(value: Inventory | None = None) -> Network:
    """Adapt lane links to the existing path engine; unit costs are illustrative."""
    value = inventory() if value is None else value
    links: dict[str, Link] = {
        lane.key: _ShoreLink(lane.key, lane.start, lane.end, 1, 1)
        for lane in value.lanes
    }
    moves: dict[str, tuple[str, ...]] = {}
    for movement in value.movements:
        if movement.status != "absent":
            moves[movement.from_lane] = (
                *moves.get(movement.from_lane, ()),
                movement.to_lane,
            )
    return Network(links, moves)


def inspect_direction(direction: str) -> dict[str, object]:
    """Shared bounded demo report: shore path and both crossing directions."""
    if direction not in ("east", "west"):
        raise ValueError("direction must be east or west")
    entry_shore, exit_shore = (
        ("sf", "oakland") if direction == "east" else ("oakland", "sf")
    )
    entry_index, exit_index = (1, 2) if direction == "east" else (2, 1)
    entry = f"{direction}.{entry_shore}.ramp.{entry_index}"
    exit_lane = f"{direction}.{exit_shore}.ramp.{exit_index}"
    deck = f"{direction}.deck.D3"
    network = build_network()
    crossing = tuple(
        network.route(left, right)
        for slot in range(1, 6)
        for left, right in (
            (f"{direction}.deck.D{slot}", "surface.crossing.1"),
            ("surface.crossing.1", f"{direction}.deck.D{slot}"),
        )
    )
    return {
        "version": VERSION,
        "direction": direction,
        "entry": entry,
        "exit": exit_lane,
        "path": network.route(entry, exit_lane),
        "crossing_checks": len(crossing),
        "crossing_routes": sum(path is not None for path in crossing),
        "deck_to_surface": network.route(deck, "surface.crossing.1"),
        "surface_to_deck": network.route("surface.crossing.1", deck),
    }


def inventory_json() -> str:
    value = inventory()
    payload = asdict(value)
    payload["lanes"] = [dict(asdict(lane), id=lane.id) for lane in value.lanes]
    payload["movements"] = [dict(asdict(move), id=move.id) for move in value.movements]
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direction", choices=("east", "west"))
    args = parser.parse_args()
    print(
        inventory_json()
        if args.direction is None
        else json.dumps(
            inspect_direction(args.direction),
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
