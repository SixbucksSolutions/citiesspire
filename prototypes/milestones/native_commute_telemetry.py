"""Keep host, file paths and identity details out of automatic notices."""

from native_corridor_telemetry import valid_field as corridor_field


def valid_field(key, value):
    if key == "mode":
        return value in ("one", "two", "one_two", "two_one")
    if key == "phase":
        return value in (
            "start",
            "mid_change",
            "save",
            "resume",
            "clear_w4",
            "queue",
            "truck_exit",
            "release",
            "final",
            "motion",
        )
    if key == "workers":
        return type(value) is int and value in (1, 2)
    return corridor_field(key, value)


def safe_fields(payload):
    return {
        k: int(v) if type(v) is bool else v
        for k, v in payload.items()
        if valid_field(k, v)
    }
