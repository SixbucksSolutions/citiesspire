"""Closed diagnostic fields for the queued-merge demo."""

PHASES = frozenset(("start", "reserve", "queue", "release", "exit", "final", "motion"))
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "queued",
        "stopped",
        "offmap",
        "completed",
        "requested",
        "held",
        "brakes",
        "matched",
        "total",
        "queries",
        "matched_queries",
        "car_exit",
        "truck_exit",
        "passed",
        "blocked",
    )
)
KEYS = NUMBERS | {"phase"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in PHASES
    return (
        key in NUMBERS
        and type(value) in (int, bool)
        and (-1 if key in ("car_exit", "truck_exit") else 0) <= value <= 1_000_000_000
    )


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
