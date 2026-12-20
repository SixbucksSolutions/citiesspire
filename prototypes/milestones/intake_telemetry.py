"""Bounded diagnostics for the static native input report."""

ENUMS = {
    "case": ("queue", "merge", "lane_choice", "diversion"),
    "proof": ("inspect", "check", "bad", "restore", "page"),
}
NUMBERS = frozenset(("matched", "total", "page", "bytes"))
KEYS = frozenset(ENUMS) | NUMBERS | {"passed", "state_matched", "rejected"}


def valid_field(key, value):
    if key in ENUMS:
        return type(value) is str and value in ENUMS[key]
    if key in ("passed", "state_matched", "rejected"):
        return type(value) is bool
    return key in NUMBERS and type(value) is int and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {key: value for key, value in payload.items() if valid_field(key, value)}
