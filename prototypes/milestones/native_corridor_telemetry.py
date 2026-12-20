"""Bounded viewer diagnostics. Leave all entity and lane IDs in local recordings."""

PHASES = {
    "start",
    "merge",
    "island",
    "weave",
    "receiver",
    "queue",
    "truck_exit",
    "release",
    "car_exit",
    "final",
    "motion",
}


def valid_field(key, value):
    if key in (
        "complete",
        "passed",
        "running",
        "verified",
        "gate_open",
        "west_open",
        "car_done",
        "truck_done",
    ):
        return type(value) in (int, bool) and value in (0, 1)
    if key == "phase":
        return isinstance(value, str) and value in PHASES
    if key == "mode":
        return value in ("held", "open")
    if type(value) is not int:
        return False
    if key == "speed":
        return value in (1, 2, 4)
    if key == "slot":
        return value in (0, 101)
    if key in ("step", "matched", "total", "waiting"):
        return 0 <= value <= 100_000
    if key in ("car_claims", "truck_claims"):
        return 0 <= value <= 4
    if key == "used":
        return 0 <= value <= 3
    return (
        key
        in (
            "active",
            "requested",
            "offmap",
            "completed",
            "unfinished",
            "queued",
            "deck_queue",
        )
        and 0 <= value <= 26
    )


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
