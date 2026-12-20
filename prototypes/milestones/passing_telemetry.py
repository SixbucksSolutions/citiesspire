"""Closed diagnostic vocabulary for passing playback."""

PHASES = frozenset(
    (
        "start",
        "queue",
        "merge",
        "ready",
        "claim",
        "alongside",
        "dual",
        "release",
        "brake",
        "exit",
        "final",
        "motion",
    )
)
NUMBERS = frozenset(
    (
        "enabled",
        "step",
        "running",
        "speed",
        "complete",
        "base_brakes",
        "brakes",
        "base_completed",
        "completed",
        "pass_count",
        "held",
        "focus_saved",
        "others_saved",
        "net_saved",
        "paired",
        "matched",
        "total",
        "passed",
        "verified",
    )
)
KEYS = NUMBERS | {"phase"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    minimum = (
        -1_000_000_000 if key in ("focus_saved", "others_saved", "net_saved") else 0
    )
    return minimum <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
