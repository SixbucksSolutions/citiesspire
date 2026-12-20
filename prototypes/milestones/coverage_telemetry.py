"""Bounded projection of display choices, never part of the traffic record."""

STOPS = {
    "start": "Start",
    "join": "Join",
    "clear": "Rear clear",
    "island": "Island",
    "exit": "Exit",
    "arrived": "Arrived",
    "final": "Final",
}
PRESET_LABELS = {
    "sf": "From SF",
    "oakland": "From Oakland",
    "east_exit": "YBI east exit",
    "west_exit": "YBI west exit",
    "east_entry": "YBI east entry",
    "west_entry": "YBI west entry",
}
COUNTS = {
    "step",
    "index",
    "completed",
    "visited",
    "sections",
    "held",
    "allowed",
    "blocked",
    "missing",
    "extra",
    "illegal",
    "unreachable",
    "matched",
    "total",
}
FLAGS = {"running", "arrived", "complete", "fault", "matrix", "passed", "verified"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and (value == "motion" or value in STOPS)
    if key == "direction":
        return type(value) is str and value in ("east", "west")
    if key in FLAGS:
        return type(value) in (int, bool) and value in (0, 1)
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    return key in COUNTS and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
