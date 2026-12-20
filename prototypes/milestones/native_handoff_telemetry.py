"""Closed vocabulary for the native reservation transfer."""

from busy_telemetry import valid_field as busy_field


def valid_field(key, value):
    if key in ("held", "fixed_held"):
        return type(value) is int and value in (0, 2, 4, 6, 8, 12)
    if key == "slot":
        return type(value) is int and value in (0, 3)
    if key == "fault":
        return type(value) in (int, bool) and value in (0, 1)
    if key in ("moved", "offmap"):
        return type(value) is int and 0 <= value <= 30
    return busy_field(key, value)


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
