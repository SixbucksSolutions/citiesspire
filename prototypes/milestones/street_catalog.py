"""Portable street definitions and geometric land accounting for the A–B block.

JSON v1 has ``version``, ``key``, ``name`` and ordered ``parts``. Each part has
``key``, ``kind``, ``width`` (metres), ``direction`` and ``access``. Non-travel
parts use null direction/access. IDs are derived from authored keys, never JSON
execution order. This bounded study supports one or two travel lanes each way.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from sim_identity import entity_id

KEYS = ("base", "local", "wide", "custom")
ROW = 14
_WORLD = "street-study-ab-v1"


@dataclass(frozen=True)
class Part:
    key: str
    kind: str
    width: float
    direction: str | None
    access: str | None

    @property
    def id(self) -> str:
        return entity_id(
            0,
            "lane" if self.kind == "travel" else "street_part",
            self.key,
            world=_WORLD,
        )


@dataclass(frozen=True)
class Street:
    key: str
    name: str
    parts: tuple[Part, ...]

    @property
    def width(self) -> float:
        return math.fsum(part.width for part in self.parts)

    @property
    def lanes(self) -> tuple[Part, ...]:
        return tuple(part for part in self.parts if part.kind == "travel")

    def snapshot(self) -> dict:
        return {
            "version": 1,
            "key": self.key,
            "name": self.name,
            "parts": [
                {
                    "key": p.key,
                    "kind": p.kind,
                    "width": p.width,
                    "direction": p.direction,
                    "access": p.access,
                }
                for p in self.parts
            ],
        }


def _parse(data: object, *, external: bool = False) -> Street:
    if not isinstance(data, dict) or set(data) != {"version", "key", "name", "parts"}:
        raise ValueError("Expected street version, key, name and parts")
    if type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Unsupported street version")
    if (
        data["key"] not in KEYS
        or not isinstance(data["name"], str)
        or not data["name"].strip()
    ):
        raise ValueError("Expected known key and nonempty name")
    if not isinstance(data["parts"], list) or not 1 <= len(data["parts"]) <= 32:
        raise ValueError("Expected a bounded ordered parts list")
    parts = []
    seen = set()
    for raw in data["parts"]:
        if not isinstance(raw, dict) or set(raw) != {
            "key",
            "kind",
            "width",
            "direction",
            "access",
        }:
            raise ValueError("Invalid street part fields")
        key, kind, width = raw["key"], raw["kind"], raw["width"]
        if (
            not isinstance(key, str)
            or not key.isascii()
            or not key.replace("_", "").isalnum()
            or key in seen
        ):
            raise ValueError("Expected distinct portable part keys")
        if kind not in ("travel", "sidewalk", "bike", "median", "shoulder"):
            raise ValueError("Unknown physical part kind")
        if (
            type(width) not in (int, float)
            or not 0 < width <= 20
            or not math.isfinite(width)
        ):
            raise ValueError("Part width must be finite and positive metres")
        direction, access = raw["direction"], raw["access"]
        if kind == "travel":
            if (
                key not in ("ab", "ab2", "ba", "ba2")
                or direction != ("east" if key.startswith("ab") else "west")
                or access not in ("all", "local")
            ):
                raise ValueError("Invalid travel lane identity, direction or access")
        elif (
            direction is not None
            or access is not None
            or key in ("ab", "ab2", "ba", "ba2")
        ):
            raise ValueError(
                "Non-travel parts have null direction/access and separate keys"
            )
        parts.append(Part(key, kind, float(width), direction, access))
        seen.add(key)
    lanes = [p for p in parts if p.kind == "travel"]
    if not {"ab", "ba"}.issubset(seen) or [p.direction for p in lanes] != sorted(
        [p.direction for p in lanes], reverse=True
    ):
        raise ValueError("Require continuing lanes and west lanes before east lanes")
    street = Street("custom" if external else data["key"], data["name"], tuple(parts))
    if street.width > 32:
        raise ValueError("Street width exceeds the supported 32 metre diagram")
    return street


def _stock(key: str) -> dict:
    def part(k, kind, width, direction=None, access=None):
        return {
            "key": k,
            "kind": kind,
            "width": width,
            "direction": direction,
            "access": access,
        }

    access = "local" if key == "local" else "all"
    parts = [
        part("north_walk", "sidewalk", 2),
        part("ba", "travel", 3, "west", access),
        part("ab", "travel", 3, "east", access),
        part("south_walk", "sidewalk", 2),
    ]
    if key == "wide":
        parts = [
            part("north_walk", "sidewalk", 2),
            part("north_bike", "bike", 2),
            part("ba", "travel", 3.5, "west", "all"),
            part("ba2", "travel", 3.5, "west", "all"),
            part("median", "median", 2),
            part("ab2", "travel", 3.5, "east", "all"),
            part("ab", "travel", 3.5, "east", "all"),
            part("south_bike", "bike", 2),
            part("south_walk", "sidewalk", 2),
        ]
    return {
        "version": 1,
        "key": key,
        "name": {
            "base": "Two lanes and sidewalks",
            "local": "Local deliveries only",
            "wide": "Four lanes with median and cycle lanes",
        }[key],
        "parts": parts,
    }


def load(key: str, custom: Path | None = None) -> Street:
    if key not in KEYS:
        raise ValueError("Unknown street catalog key")
    if key == "custom":
        path = (
            custom
            if custom is not None
            else Path(__file__).with_name("street_example.json")
        )
        return _parse(
            json.loads(
                path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields
            ),
            external=True,
        )
    return _parse(_stock(key))


def from_snapshot(definition: dict) -> Street:
    """Revalidate a saved custom definition without reading a mutable file."""
    return _parse(definition, external=True)


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


@dataclass(frozen=True)
class Parcel:
    id: str
    building_id: str
    use: str
    lot: tuple[float, float, float, float]
    building: tuple[float, float, float, float]


def _parcels() -> tuple[Parcel, ...]:
    result = []
    for side, sign in (("north", -1), ("south", 1)):
        for index in range(7):
            x = index * 14.0 + 1
            frontage = 15.0 if index == 6 else 7.0
            setback = (8.0, 10.0, 13.0, 8.0, 10.0, 13.0, 18.0)[index]
            ys = sorted((sign * frontage, sign * 33.0))
            bys = sorted((sign * setback, sign * (setback + 9)))
            key = f"{side}_{index}"
            result.append(
                Parcel(
                    entity_id(0, "parcel", key, world=_WORLD),
                    entity_id(0, "building", key, world=_WORLD),
                    ("Homes", "Market", "Office")[index % 3],
                    (x, ys[0], x + 12, ys[1]),
                    (x + 2, bys[0], x + 10, bys[1]),
                )
            )
    return tuple(result)


PARCELS = _parcels()


@dataclass(frozen=True)
class Impact:
    affected: tuple[Parcel, ...]
    removed: tuple[Parcel, ...]
    extra_area: float


def impact(street: Street) -> Impact:
    """Positive-area overlap only: touching a boundary displaces no land/building."""
    half = street.width / 2

    def overlaps(box):
        return (
            min(box[2], 100) - max(box[0], 0) > 1e-9
            and min(box[3], half) - max(box[1], -half) > 1e-9
        )

    return Impact(
        tuple(p for p in PARCELS if overlaps(p.lot)),
        tuple(p for p in PARCELS if overlaps(p.building)),
        max(0.0, street.width - ROW) * 100,
    )
