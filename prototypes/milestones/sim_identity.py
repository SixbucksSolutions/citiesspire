"""Stable entity keys and byte-stable JSON for the simulation clock."""

import hashlib
import json
import re
from uuid import UUID

_CLOCK_IDS = {"session", "run", "difference"}


def _prefix(kind: str) -> str:
    """Keep the original kind in the seed input. Only its display label changes."""
    if not isinstance(kind, str) or not kind:
        raise ValueError("Expected an ID kind")
    label = re.sub(r"[^a-z0-9]+", "_", kind.lower()).strip("_")
    if not label:
        raise ValueError("Expected an ID kind")
    return ("decision" if kind == "fork" else label) + "_"


def typed_id(kind: str, value: UUID) -> str:
    """Attach a readable kind to a canonical UUID, with no new random draw."""
    prefix = _prefix(kind)
    if value.version != (7 if kind in _CLOCK_IDS else 4):
        raise ValueError(f"Unexpected UUID version for {kind}")
    return prefix + str(value)


def parse_id(value: object, kind: str, *, legacy: bool = False) -> UUID:
    """Require an exact type and UUID spelling. Only old readers opt into bare IDs."""
    prefix = _prefix(kind)
    if not isinstance(value, str) or len(value) not in (36, 36 + len(prefix)):
        raise ValueError(f"Expected a {kind} ID")
    bare = not value.startswith(prefix)
    if bare and not legacy:
        raise ValueError(f"Expected a {kind} ID")
    suffix = value if bare else value[len(prefix) :]
    parsed = UUID(suffix)
    versions = (7,) if kind in _CLOCK_IDS else (4,)
    if bare and kind in ("session", "run"):
        versions = (4, 7)
    if str(parsed) != suffix or parsed.version not in versions:
        raise ValueError(f"Invalid {kind} ID")
    return parsed


def json_bytes(value):
    """One UTF-8 JSON value, without a newline or platform-specific formatting."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def entity_id(seed, kind, key, *, world="peninsula"):
    """Name a spawn by its logical origin, independent of execution order.

    Use immutable authored keys or an ordered tuple such as (parent, event,
    child_index). Include a generation in the key when a site can be rebuilt.
    """
    parts = key if isinstance(key, tuple) else (key,)
    if (
        type(seed) is not int
        or not all(isinstance(v, str) and v.strip() for v in (kind, world))
        or not parts
        or any(type(p) not in (int, str) or p == "" for p in parts)
    ):
        raise ValueError("Expected a seed, world, entity type and stable creation key")
    if kind == "vehicle" and world == "peninsula" and type(key) is int:
        # Preserve the original UUID bytes across ID format versions.
        payload = f"vehicle-id-v1/{seed}/{key}".encode("ascii")
    else:
        payload = json_bytes(["entity-v1", world, seed, kind, key])
    draw = hashlib.blake2s(payload, digest_size=16).digest()
    return typed_id(kind, UUID(bytes=draw, version=4))


def vehicle_id(seed, slot):
    return entity_id(seed, "vehicle", slot)


def creation(seed, kind, key, *, created_tick, created_substep=0, world="peninsula"):
    """Record simulation time separately from identity, including map setup at 0."""
    if any(type(n) is not int or n < 0 for n in (created_tick, created_substep)):
        raise ValueError("Expected nonnegative integer simulation coordinates")
    return {
        "id": entity_id(seed, kind, key, world=world),
        "type": kind,
        "created_tick": created_tick,
        "created_substep": created_substep,
    }
