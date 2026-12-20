"""Closed diagnostic vocabulary for Oakland connection playback."""

from sf_telemetry import KEYS as BASE_KEYS
from sf_telemetry import NUMBERS as BASE_NUMBERS
from sf_telemetry import SEGMENTS as BASE_SEGMENTS
from sf_telemetry import connection_field

__all__ = ["KEYS", "NUMBERS", "PHASES", "SEGMENTS", "safe_fields", "valid_field"]

PHASES = frozenset(
    (
        "start",
        "bypass",
        "entry",
        "yield",
        "meter",
        "merge",
        "deck",
        "exit",
        "plaza",
        "final",
        "motion",
    )
)
SEGMENTS = BASE_SEGMENTS | {
    "bypass",
    "fan",
    "meter",
    "plaza",
    "gain",
    "split",
    "branch",
    "approach",
    "receiving",
}
COUNTS = frozenset(("east_delay", "west_delay", "yielding", "requested"))
KEYS = BASE_KEYS | COUNTS
NUMBERS = BASE_NUMBERS | COUNTS


def valid_field(key, value):
    if key in ("east", "west"):
        return type(value) is str and value in SEGMENTS
    if key in COUNTS:
        return type(value) is int and 0 <= value <= 1_000_000_000
    return connection_field(key, value, phases=PHASES, maximum_index=15)


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
