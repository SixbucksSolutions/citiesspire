"""Streaming Python reference for Bay Bridge workday trip demand."""

from collections.abc import Iterator
from heapq import merge

import day_demand
import sim_identity

MAX_SEED = 2**53 - 1


def legacy_record(seed: int, direction: str, sample: day_demand.DemandSample) -> dict:
    return {
        "class": "truck" if sample.truck else "car",
        "direction": direction,
        "second": sample.second,
        "slot": sample.slot,
        "vehicle": sample.identity(seed, direction),
        "driver": sim_identity.creation(
            seed,
            "citizen",
            (direction, sample.slot),
            created_tick=sample.second,
            world=day_demand.WORLD,
        ),
    }


def _encode(seed: int, direction: str, sample: day_demand.DemandSample) -> bytes:
    return sim_identity.json_bytes(legacy_record(seed, direction, sample)) + b"\n"


def _directional(
    seed: int, direction: str
) -> Iterator[tuple[str, day_demand.DemandSample]]:
    for sample in day_demand.demand(seed, direction):
        yield direction, sample


def ordered_samples(seed: int) -> Iterator[tuple[str, day_demand.DemandSample]]:
    """Stable merge by second, preserving west before east and numeric slot order."""
    if type(seed) is not int or seed < -MAX_SEED or seed > MAX_SEED:
        raise ValueError(f"Expected integer seed in -{MAX_SEED}..{MAX_SEED}")
    return merge(
        *(_directional(seed, direction) for direction in day_demand.DIRECTIONS),
        key=lambda pair: pair[1].second,
    )


def reference(seed: int) -> Iterator[bytes]:
    """Yield the legacy canonical JSON lines in desired departure order."""
    return (
        _encode(seed, direction, sample) for direction, sample in ordered_samples(seed)
    )
