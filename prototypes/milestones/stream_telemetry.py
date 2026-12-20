"""Only the finite replay controls and display measurements may leave the viewer."""

LABELS = {
    "start": "Start",
    "queue": "Queue",
    "halfway": "Halfway",
    "before": "Before",
    "gate": "Gate",
    "after": "After",
    "reserve": "Reserve",
    "release": "Release",
    "final": "Final",
}
CASES = {"short": "Short run", "double": "Double run", "delayed": "Delay gate"}
COUNTS = {
    "step",
    "waves",
    "wave",
    "local_step",
    "queued",
    "kept",
    "changed",
    "matched",
    "total",
    "preview_matches",
    "peak_kib",
    "short_kib",
    "double_kib",
}
FLAGS = {
    "open",
    "detected",
    "running",
    "complete",
    "passed",
    "verified",
    "reproduced",
    "preview_error",
    "unavailable",
}


def valid_field(key, value):
    if key == "phase":
        return type(value) is str and value in LABELS
    if key == "mode":
        return type(value) is str and value in CASES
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
