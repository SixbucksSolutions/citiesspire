"""Streaming Python reference for Bay Bridge workday trip demand."""

from collections.abc import Iterator

import day_demand
import sim_identity

MAX_SEED = 2**53 - 1


def _encode(seed: int, direction: str, request: day_demand.Request) -> bytes:
    row = {
        "class": "truck" if request.truck else "car",
        "direction": direction,
        "second": request.second,
        "slot": request.slot,
        "vehicle": request.identity(seed, direction),
        "driver": sim_identity.creation(
            seed,
            "citizen",
            (direction, request.slot),
            created_tick=request.second,
            world=day_demand.WORLD,
        ),
    }
    return sim_identity.json_bytes(row) + b"\n"


def _stream(seed: int) -> Iterator[bytes]:
    west_iter = iter(day_demand.demand(seed, "west"))
    east_iter = iter(day_demand.demand(seed, "east"))
    west = next(west_iter, None)
    east = next(east_iter, None)
    while west is not None and east is not None:
        if west.second <= east.second:
            yield _encode(seed, "west", west)
            west = next(west_iter, None)
        else:
            yield _encode(seed, "east", east)
            east = next(east_iter, None)
    while west is not None:
        yield _encode(seed, "west", west)
        west = next(west_iter, None)
    while east is not None:
        yield _encode(seed, "east", east)
        east = next(east_iter, None)


def reference(seed: int) -> Iterator[bytes]:
    """Yield one canonical JSON line per workday trip in departure order."""
    if type(seed) is not int or seed < -MAX_SEED or seed > MAX_SEED:
        raise ValueError(f"Expected integer seed in -{MAX_SEED}..{MAX_SEED}")
    return _stream(seed)
