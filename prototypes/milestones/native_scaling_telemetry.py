"""Only bounded report coordinates, counters and rates leave the viewer."""

PHASES = {
    "one",
    "two",
    "first_dip",
    "fastest",
    "limit",
    "sample",
    "difference",
    "error",
}
FIELDS = {
    "links": 96,
    "workers": 64,
    "fastest": 64,
    "dip": 64,
    "step": 64,
    "speed": 4,
    "peak": 100000,
    "finished": 100000,
    "unfinished": 100000,
    "transfers": 100000,
    "matched": 1080,
    "total": 1080,
    "first": 1080,
    "comparison_count": 2000000,
    "speedup_milli": 10000000,
    "worst_us": 1000000000,
    "rate": 1000000000,
    "peak_kib": 1000000000,
    "changing": 100000,
}


def valid_field(key, value):
    if key in (
        "running",
        "complete",
        "passed",
        "verified",
        "detected",
        "injected",
        "unavailable",
    ):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return type(value) is str and value in PHASES
    return key in FIELDS and type(value) is int and 0 <= value <= FIELDS[key]


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
