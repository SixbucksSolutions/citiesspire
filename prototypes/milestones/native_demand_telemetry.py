"""Allow bounded workday counts and UI choices, never vehicle or driver IDs."""

PHASES = {
    "start",
    "first",
    "west_peak",
    "morning",
    "east_peak",
    "evening",
    "final",
    "clock",
}


def valid_field(key, value):
    if key in ("complete", "passed", "running", "verified"):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and value in PHASES
    if key == "side":
        return value in ("west", "east")
    if key == "kind":
        return value in ("car", "truck")
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key == "step":
        return 0 <= value <= 288
    if key == "until":
        return 0 <= value <= 86400 and value % 300 == 0
    if key in ("matched", "total", "requests", "west", "east", "cars", "trucks"):
        return 0 <= value <= 231000
    return False


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
