"""Stable entity keys and byte-stable JSON for the simulation clock."""

import hashlib
import json
from uuid import UUID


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
        # Existing traffic fixtures and mods compare these exact bytes.
        payload = f"vehicle-id-v1/{seed}/{key}".encode("ascii")
    else:
        payload = json_bytes(["entity-v1", world, seed, kind, key])
    draw = hashlib.blake2s(payload, digest_size=16).digest()
    return str(UUID(bytes=draw, version=4))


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
