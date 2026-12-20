"""Closed, bounded diagnostic fields for busy-merge playback."""

import math

PHASES = frozenset(
    (
        "start",
        "peak",
        "reserve",
        "before",
        "transfer",
        "receive",
        "release",
        "exit",
        "final",
        "motion",
    )
)
OWNERS = frozenset(("owner", "executor", "fixed_owner", "fixed_executor"))
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "verified",
        "boundary",
        "load_a",
        "load_b",
        "fixed_a",
        "fixed_b",
        "crossings",
        "requested",
        "completed",
        "queued",
        "matched",
        "total",
        "passed",
    )
)
KEYS = NUMBERS | OWNERS | {"phase", "x", "held", "fixed_held"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key == "x":
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and abs(value) <= 1_000_000_000
        )
    if key in OWNERS:
        return type(value) is int and value in (-1, 0, 1)
    if key in ("held", "fixed_held"):
        return type(value) is int and value in (0, 2, 4, 6)
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    return 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
