"""Only forward bounded playtest counters, never local paths or entity IDs."""

PHASES = {
    "start",
    "am",
    "peak",
    "pm",
    "evening",
    "midnight",
    "drain",
    "last_exit",
    "cutoff",
    "motion",
}


def valid_field(key, value):
    if key in (
        "running",
        "complete",
        "passed",
        "cleared",
        "cutoff",
        "verified",
        "unavailable",
    ):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and value in PHASES
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key in ("elapsed", "peak_elapsed", "matched", "total", "drain_steps"):
        return 0 <= value <= 2 * 86400 * 12
    if key == "step":
        return 0 <= value <= 1800
    if key == "worst_us":
        return 0 <= value <= 10**9
    return (
        key
        in (
            "requested",
            "active",
            "arrived",
            "waiting",
            "offmap",
            "unfinished",
            "unserved",
            "west_active",
            "east_active",
            "cars",
            "trucks",
            "midnight_backlog",
            "peak_active",
        )
        and 0 <= value <= 231000
    )


def safe_fields(data):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in data.items()
        if valid_field(k, v)
    }
