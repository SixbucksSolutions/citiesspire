"""Closed diagnostic vocabulary for native route playback."""

from diversion_telemetry import MODES, ROUTES
from diversion_telemetry import NUMBERS as DIVERSION_NUMBERS

PHASES = frozenset(
    (
        "start",
        "motion",
        "report",
        "approach",
        "closure",
        "decision",
        "branch",
        "waiting",
        "release",
        "final",
    )
)
NUMBERS = DIVERSION_NUMBERS | {"informed", "gate_open", "city_tick", "late"}
TIMES = frozenset(("warn_tick", "decision", "first_report"))
KEYS = NUMBERS | TIMES | {"phase", "mode", "route"}


def valid_field(key, value):
    choices = {"phase": PHASES, "mode": MODES, "route": ROUTES}
    if key in choices:
        return type(value) is str and value in choices[key]
    if key in TIMES:
        return type(value) is int and -1 <= value <= 1_000_000_000
    return key in NUMBERS and type(value) in (int, bool) and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
