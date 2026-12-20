"""Closed diagnostic vocabulary for native merge playback."""

import math

PHASES = frozenset(
    ("start", "yield", "reserve", "release", "car", "truck", "final", "motion")
)
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "brakes",
        "completed",
        "requested",
        "total",
        "matched",
        "passed",
        "verified",
        "owner",
        "car_exit",
        "truck_exit",
    )
)
KEYS = NUMBERS | {"phase", "gap", "needed"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key in ("gap", "needed"):
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and (-1_000_000_000 if key == "gap" else 0) <= value <= 1_000_000_000
        )
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    return (
        (-1 if key in ("owner", "car_exit", "truck_exit") else 0)
        <= value
        <= 1_000_000_000
    )


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
