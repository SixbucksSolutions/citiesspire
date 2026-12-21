"""Only send bounded counters. Recorded identities and raw files stay local."""

PHASES = ("lead_in", "rush", "hour_end", "peak_queue", "cutoff", "motion")


def valid_field(key, value):
    if key in ("running", "complete", "verified", "passed", "unavailable"):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return value in PHASES
    if key == "slowest":
        return value in ("west", "east", "coordination")
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key == "percent":
        return value in (25, 50, 100)
    limits = {
        "step": 420,
        "second": 36000,
        "matched": 302400,
        "total": 302400,
        "worst_us": 10**9,
        "peak_step": 420,
    }
    if key in limits:
        return 0 <= value <= limits[key]
    return (
        key
        in (
            "requested",
            "active",
            "offmap",
            "arrived",
            "unfinished",
            "waiting",
            "fifo_arrived",
            "fifo_waiting",
            "west_exit",
            "visible",
            "stopped",
            "west_requested",
            "east_requested",
        )
        and 0 <= value <= 231000
    )


def safe_fields(data):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in data.items()
        if valid_field(k, v)
    }
