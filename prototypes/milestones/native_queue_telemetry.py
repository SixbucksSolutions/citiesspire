"""Closed diagnostic vocabulary for native queue playback."""

PHASES = frozenset(
    ("start", "approach", "queue", "gate", "exit", "horizon", "final", "motion")
)
ROADS = frozenset(
    ("us101", "i280", "surface", "freeway", "bridge", "pending", "outside", "exited")
)
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "tick",
        "substep",
        "slot",
        "vehicle_speed",
        "front",
        "queued",
        "offmap",
        "completed",
        "waiting",
        "requested",
        "matched",
        "total",
        "freeway",
        "passed",
        "verified",
    )
)
KEYS = NUMBERS | {"phase", "road"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    if key == "road":
        return type(value) is str and value in ROADS
    if key not in NUMBERS or type(value) not in (int, bool):
        return False
    return (-1 if key == "front" else 0) <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
