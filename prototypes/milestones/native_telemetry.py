"""Closed, bounded diagnostics for the native calculation experiment."""

ENUMS = {
    "backend": ("python", "rust"),
    "proof": ("inspect", "compare", "fault", "benchmark"),
}
NUMBERS = frozenset(
    (
        "step",
        "matched_queries",
        "queries",
        "matched_steps",
        "steps",
        "probe_slot",
        "lane",
        "leader",
        "fault_step",
        "python_us",
        "rust_us",
    )
)
KEYS = frozenset(ENUMS) | NUMBERS | {"passed", "detected"}


def valid_field(key, value):
    if key in ENUMS:
        return type(value) is str and value in ENUMS[key]
    if key in ("passed", "detected"):
        return type(value) is bool
    if key == "leader" and value is None:
        return True
    return key in NUMBERS and type(value) is int and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {key: value for key, value in payload.items() if valid_field(key, value)}
