"""Small, closed vocabulary for the paired exit demonstration."""

LABELS = {
    "start": "Start",
    "deck": "Deck",
    "stopped": "First stop",
    "full": "Exit full",
    "peak_queue": "Peak queue",
    "release": "Release",
    "space": "Space opens",
    "last_entry": "Last entry",
    "final": "Final",
}
COUNTS = {
    "step",
    "matched",
    "total",
    "used",
    "free",
    "deck_queue",
    "entered",
    "cleared",
    "completed",
    "open_completed",
    "unfinished",
}
FLAGS = {"gate_open", "running", "complete", "passed", "verified"}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and (value == "motion" or value in LABELS)
    if key in FLAGS:
        return type(value) in (int, bool) and value in (0, 1)
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key == "leader":
        return -1 <= value < 10
    return key in COUNTS and 0 <= value <= 1_000_000_000


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
