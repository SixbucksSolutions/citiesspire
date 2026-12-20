"""Closed diagnostic vocabulary for cross-worker handoff playback."""

import math

PHASES = frozenset(
    (
        "start",
        "reserve",
        "queue",
        "before",
        "transfer",
        "receive",
        "release",
        "exit",
        "final",
        "motion",
    )
)
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "owner",
        "executor",
        "held",
        "crossings",
        "queued",
        "completed",
        "requested",
        "matched",
        "total",
        "passed",
        "verified",
    )
)
KEYS = NUMBERS | {"phase", "x"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key == "x":
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and -1_000_000_000 <= value <= 1_000_000_000
        )
    if key in ("owner", "executor"):
        return type(value) is int and value in (-1, 0, 1)
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    return 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
