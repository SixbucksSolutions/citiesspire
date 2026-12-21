"""Bound the playback feedback to counters and fixed policy names."""

PHASES = {
    "Request": "request",
    "Before": "before",
    "Pull out": "pull_out",
    "Lane clear": "lane_clear",
    "Alongside": "alongside",
    "Return": "return",
    "Back in": "back_in",
    "First exit": "first_exit",
    "Arrivals": "arrivals",
    "Midnight": "midnight",
    "Clear": "clear",
}


def valid_field(key, value):
    if key in ("running", "complete", "verified", "passed", "unavailable", "changing"):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and (
            value in PHASES.values() or value == "motion"
        )
    if key == "mode":
        return value in ("all", "mixed", "toggle")
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key in ("step", "clearance", "base_clearance"):
        return 0 <= value <= 2073600
    if key in ("total", "matched"):
        return 0 <= value <= 8294400
    if key in (
        "earlier",
        "later",
        "same",
        "midnight",
        "base_midnight",
        "peak",
        "base_peak",
        "slot",
        "truck",
    ):
        return -1 <= value <= 231000
    if key in ("lane", "base_lane"):
        return 0 <= value <= 5
    if key in ("saved", "net", "brake_delta", "waiting_delta", "passes"):
        return abs(value) <= 231000 * 2073600
    return False


def safe_fields(data):
    return {
        key: int(v) if type(v) is bool else v
        for key, v in data.items()
        if valid_field(key, v)
    }
