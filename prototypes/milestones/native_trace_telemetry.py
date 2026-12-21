"""Bounded trace timing diagnostics. File names and raw errors stay local."""

LIMITS = {
    "step": 1135,
    "movement": 1134,
    "peak_step": 1134,
    "committed": 1135,
    "written": 1135,
    "pending": 1135,
    "unwritten": 1135,
    "buffer_kib": 16384,
    "peak_kib": 16384,
    "peak_lines": 1135,
    "completed": 26,
    "active": 26,
    "workers": 2,
    "matched": 1135,
    "total": 1135,
    "native_us": 10**10,
    "loop_us": 10**10,
    "sync_loop_us": 10**10,
    "total_us": 10**10,
    "flush_us": 10**10,
    "drain_us": 10**10,
}


def valid_field(key, value):
    if key == "mode":
        return value in ("queued", "slow", "failed")
    if key == "phase":
        return value in (
            "start",
            "checkpoint",
            "first_missing",
            "peak_memory",
            "last_commit",
            "finish",
            "motion",
        )
    if key == "speed":
        return type(value) is int and value in (1, 2, 4)
    if key in (
        "complete",
        "running",
        "recorded",
        "passed",
        "verified",
        "prefix_verified",
        "failure_seen",
        "unavailable",
        "fault",
    ):
        return type(value) in (int, bool) and value in (0, 1)
    return key in LIMITS and type(value) is int and 0 <= value <= LIMITS[key]


def safe_fields(data):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in data.items()
        if valid_field(k, v)
    }
