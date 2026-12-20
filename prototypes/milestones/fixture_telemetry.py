"""Closed diagnostic vocabulary for portable fixture proof reports."""

ENUMS = {
    "case": ("queue", "merge", "lane_choice", "diversion"),
    "proof": ("inspect", "replay", "change", "restore"),
}
NUMBERS = frozenset(
    (
        "matched",
        "total",
        "cases",
        "records",
        "runs",
        "first_record",
        "tick",
        "before_value",
        "after_value",
    )
)
KEYS = frozenset(ENUMS) | NUMBERS | {"passed", "changed"}


def valid_field(key, value):
    if key in ENUMS:
        return type(value) is str and value in ENUMS[key]
    if key in ("passed", "changed"):
        return type(value) is bool
    return key in NUMBERS and type(value) is int and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {key: value for key, value in payload.items() if valid_field(key, value)}
