"""Closed diagnostic vocabulary for two-way bridge playback."""

from sim_identity import parse_id

PHASES = frozenset(
    (
        "start",
        "deck",
        "claim",
        "crossing",
        "receiving",
        "queue",
        "release",
        "final",
        "motion",
    )
)
SEGMENTS = frozenset(("pending", "approach", "deck", "receiving", "completed"))
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "slot",
        "lane",
        "held",
        "east_queued",
        "west_queued",
        "east_completed",
        "west_completed",
        "requested",
        "completed",
        "unfinished",
        "passed",
        "matched",
        "total",
        "verified",
    )
)
KEYS = NUMBERS | {"phase", "direction", "segment", "id"}


def valid_field(key, value):
    choices = {"phase": PHASES, "direction": ("east", "west"), "segment": SEGMENTS}
    if key in choices:
        return type(value) is str and value in choices[key]
    if key == "id":
        try:
            parse_id(value, "vehicle")
        except TypeError, ValueError, AttributeError:
            return False
        return True
    if key not in NUMBERS:
        return False
    maximum = {
        "lane": 5,
        "held": 63,
        "speed": 4,
        "running": 1,
        "complete": 1,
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
