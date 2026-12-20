"""Closed diagnostics for native passing and exit-weave playback."""

import math

PHASES = frozenset(
    (
        "start",
        "merge",
        "reserve",
        "release",
        "overtake",
        "brake",
        "gap",
        "cutoff",
        "fork",
        "final",
        "motion",
    )
)
OUTCOMES = frozenset(
    (
        "pending",
        "through",
        "changing",
        "approaching",
        "committed",
        "exit",
        "missed",
        "completed",
        "passing",
    )
)
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "matched",
        "total",
        "passed",
        "verified",
        "left_lane",
        "right_lane",
        "left_held",
        "right_held",
        "left_completed",
        "right_completed",
        "saved",
        "rejected",
    )
)
KEYS = NUMBERS | {"case", "phase", "left_outcome", "right_outcome", "gap", "needed"}


def valid_field(key, value):
    if key == "case":
        return type(value) is str and value in ("pass", "weave")
    if key == "phase":
        return type(value) is str and value in PHASES
    if key in ("left_outcome", "right_outcome"):
        return type(value) is str and value in OUTCOMES
    if key in ("gap", "needed"):
        return (
            type(value) in (int, float)
            and math.isfinite(value)
            and -1_000_000_000 <= value <= 1_000_000_000
        )
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    if key in ("left_held", "right_held"):
        return value in (0, 2, 4, 8, 6, 12)
    maximum = (
        3
        if key in ("left_lane", "right_lane")
        else 5
        if key in ("left_completed", "right_completed")
        else 1_000_000_000
    )
    return (-1_000_000_000 if key == "saved" else 0) <= value <= maximum


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
