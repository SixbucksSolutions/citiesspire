"""Bounded recovery diagnostics. Never emit paths, checkpoint contents or IDs."""

PHASES = {
    "checkpoint",
    "resume",
    "clear_w4",
    "before",
    "gate",
    "difference",
    "motion",
    "final",
}


def valid_field(key, value):
    if key in (
        "complete",
        "running",
        "passed",
        "branch_passed",
        "delayed",
        "gate_open",
        "verified",
        "detected",
    ):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and value in PHASES
    if type(value) is not int:
        return False
    if key == "slot":
        return value in (0, 101)
    if key == "speed":
        return value in (1, 2, 4)
    if key == "truck_claims":
        return 0 <= value <= 4
    if key in ("completed", "queued"):
        return 0 <= value <= 26
    return (
        key
        in (
            "step",
            "total",
            "matched",
            "after",
            "first",
            "branch_total",
            "branch_matched",
        )
        and 0 <= value <= 100000
    )


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
