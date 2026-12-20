"""Closed diagnostic vocabulary for diversion playback."""

PHASES = frozenset(
    (
        "start",
        "approach",
        "closure",
        "fork",
        "surface",
        "waiting",
        "release",
        "final",
        "motion",
    )
)
MODES = frozenset(("original", "detour", "isolated"))
ROUTES = frozenset(("freeway", "surface", "none"))
NUMBERS = frozenset(
    (
        "step",
        "running",
        "speed",
        "complete",
        "closed",
        "completed",
        "queued",
        "unfinished",
        "unserved",
        "matched",
        "total",
        "passed",
        "verified",
    )
)
KEYS = NUMBERS | {"phase", "mode", "route"}


def valid_field(key, value):
    choices = {"phase": PHASES, "mode": MODES, "route": ROUTES}
    if key in choices:
        return type(value) is str and value in choices[key]
    return key in NUMBERS and type(value) in (int, bool) and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
