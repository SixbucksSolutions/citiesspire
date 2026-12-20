"""Closed vocabulary for replay-client diagnostics, outside committed turns."""

PHASES = frozenset(
    ("start", "merge", "pass", "detour", "isolated", "bridge", "final", "motion")
)
CASES = frozenset(("merge", "pass", "detour", "isolated", "bridge"))
NUMBERS = frozenset(
    (
        "step",
        "local_step",
        "running",
        "speed",
        "complete",
        "matched",
        "total",
        "passed",
        "ids",
        "queries",
        "verified",
        "detected",
        "fault_tick",
    )
)
KEYS = NUMBERS | {"phase", "case", "camera"}


def valid_field(key, value):
    choices = {"phase": PHASES, "case": CASES, "camera": ("overview", "follow")}
    if key in choices:
        return type(value) is str and value in choices[key]
    if key not in NUMBERS:
        return False
    maximum = {
        "running": 1,
        "complete": 1,
        "passed": 1,
        "verified": 1,
        "detected": 1,
        "speed": 4,
    }.get(key, 1_000_000_000)
    return type(value) in (int, bool) and 0 <= value <= maximum


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
