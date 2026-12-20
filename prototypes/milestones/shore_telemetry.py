"""Closed diagnostic vocabulary for the static shore inventory report."""

ENUMS = {
    "direction": ("east", "west"),
    "selection": ("deck", "sf", "oakland", "crossing"),
}
KEYS = frozenset(ENUMS) | {"lanes", "estimated", "connected", "crossing_route"}


def valid_field(key, value):
    if key in ENUMS:
        return type(value) is str and value in ENUMS[key]
    if key in ("connected", "crossing_route"):
        return type(value) is bool
    if key == "lanes":
        return type(value) is int and 1 <= value <= 5
    return key == "estimated" and type(value) is int and 0 <= value <= 5


def safe_fields(payload):
    return {key: value for key, value in payload.items() if valid_field(key, value)}
