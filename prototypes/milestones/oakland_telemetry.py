"""Closed diagnostic vocabulary for Oakland connection playback."""

from sf_telemetry import KEYS, NUMBERS, SEGMENTS, connection_field

__all__ = ["KEYS", "NUMBERS", "PHASES", "SEGMENTS", "safe_fields", "valid_field"]

PHASES = frozenset(("start", "entry", "deck", "exit", "plaza", "final", "motion"))


def valid_field(key, value):
    return connection_field(key, value, phases=PHASES, maximum_index=15)


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
