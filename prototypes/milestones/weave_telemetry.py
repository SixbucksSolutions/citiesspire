"""Closed diagnostic vocabulary for paired exit-weave playback."""

import math

PHASES = frozenset(("start", "merge", "decision", "cutoff", "fork", "final", "motion"))
OUTCOMES = frozenset(
    ("approaching", "changing", "committed", "missed", "exit", "through")
)
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "requested",
        "verified",
        "passed",
        "matched",
        "total",
    )
) | frozenset(
    f"{side}_{field}"
    for side in ("open", "closed")
    for field in ("lane", "dual", "brakes", "gap", "completed", "arrival")
)
KEYS = NUMBERS | {"phase", "open_outcome", "closed_outcome"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key in ("open_outcome", "closed_outcome"):
        return type(value) is str and value in OUTCOMES
    if key in ("open_gap", "closed_gap"):
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and (value == -1 or 0 <= value <= 1_000_000_000)
        )
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    maximum = 2 if key in ("open_lane", "closed_lane") else 1_000_000_000
    return 0 <= value <= maximum


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
