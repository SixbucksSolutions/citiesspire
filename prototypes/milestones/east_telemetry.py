"""Closed diagnostic vocabulary for the eastbound trip demo."""

from sim_identity import parse_id

CAMERAS = ("follow", "approach", "deck", "receiving", "overview")
SEGMENTS = ("approach", "deck", "receiving", "pending", "queued", "completed")
NUMBERS = frozenset(
    [
        "slot",
        "step",
        "tick",
        "traffic_tick",
        "substep",
        "complete",
        "requested",
        "queued",
        "offmap",
        "completed",
        "unfinished",
        "waiting",
        "braking",
        "speed",
        "vehicle_speed",
        "held",
        "lane",
        "target",
        "running",
        "seed",
        "matched",
        "total",
        "passed",
        "x",
        "y",
        "other_x",
        "other_y",
        "other_held",
    ]
)
KEYS = NUMBERS | {"camera", "segment", "other_segment", "id", "other_id"}


def valid_field(key, value):
    if key == "camera":
        return type(value) is str and value in CAMERAS
    if key in ("segment", "other_segment"):
        return type(value) is str and value in SEGMENTS
    if key in ("id", "other_id"):
        try:
            parse_id(value, "vehicle", legacy=False)
            return True
        except ValueError, TypeError, AttributeError:
            return False
    return (
        key in NUMBERS
        and type(value) in (int, float, bool)
        and (-1_000_000_000 if key in ("x", "y", "other_x", "other_y") else 0)
        <= value
        <= 1_000_000_000
    )


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
