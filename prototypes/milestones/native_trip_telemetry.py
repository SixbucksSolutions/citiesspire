"""Allowlisted observations for the two tagged trips. IDs stay on disk."""

PHASES = {
    "Request": "request",
    "Admitted": "admitted",
    "First brake": "brake",
    "First stop": "stop",
    "On deck": "deck",
    "Exit road": "exit_road",
    "Arrived": "arrived",
}
REASONS = {
    "offmap",
    "leader",
    "seam",
    "receiver",
    "crossing",
    "terminal",
    "reserved",
    "exit",
}


def valid_field(key, value):
    if key in ("running", "complete", "verified", "passed", "unavailable"):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and (
            value in PHASES.values() or value == "motion"
        )
    if key == "reason":
        return isinstance(value, str) and value in REASONS
    if key == "side":
        return value in ("west", "east")
    if key == "kind":
        return value in ("car", "truck")
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key in ("slot", "leader"):
        return -1 <= value <= 116999
    if key in ("before", "after"):
        return -1 <= value <= 1429
    if key == "room_mm":
        return -1 <= value <= 14000000
    if key in ("movement", "index", "matched", "total", "braked", "stopped"):
        return 0 <= value <= 2 * 86400 * 12
    return key == "step" and 0 <= value <= 4 * 86400 * 12


def safe_fields(data):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in data.items()
        if valid_field(k, v)
    }
