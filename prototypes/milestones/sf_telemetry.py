"""Closed diagnostic vocabulary for SF connection playback."""

PHASES = frozenset(("start", "entry", "deck", "exit", "street", "final", "motion"))
SEGMENTS = frozenset(("pending", "ramp", "deck", "completed"))
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "index",
        "fault",
        "east_held",
        "west_held",
        "completed",
        "missing",
        "extra",
        "illegal",
        "uncertain",
        "matched",
        "total",
        "passed",
        "verified",
    )
)
KEYS = NUMBERS | {"phase", "east", "west"}


def valid_field(key, value):
    choices = {"phase": PHASES, "east": SEGMENTS, "west": SEGMENTS}
    if key in choices:
        return type(value) is str and value in choices[key]
    if key not in NUMBERS:
        return False
    maximum = {
        "index": 11,
        "speed": 4,
        "running": 1,
        "complete": 1,
        "fault": 1,
        "passed": 1,
        "verified": 1,
    }.get(key, 1_000_000_000)
    return type(value) in (int, bool) and 0 <= value <= maximum


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
