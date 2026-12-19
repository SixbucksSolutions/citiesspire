"""Closed, bounded diagnostic vocabulary for the lane-choice demo."""

MODES = ("required", "solo", "mixed", "all")
SIGNED = frozenset(("x", "y", "focus_saved", "others_saved", "net_saved"))
NUMBERS = (
    frozenset(
        (
            "slot",
            "step",
            "traffic_tick",
            "substep",
            "complete",
            "requested",
            "completed",
            "unfinished",
            "final_unfinished",
            "queued",
            "offmap",
            "peak",
            "braking",
            "required",
            "optional",
            "waiting",
            "speed",
            "vehicle_speed",
            "lane",
            "target",
            "held",
            "paired",
            "base_time",
            "current_time",
            "gainers",
            "losers",
            "largest_loss",
            "loss_slot",
            "base_unfinished",
            "matched",
            "total",
            "passed",
        )
    )
    | SIGNED
)


def valid_field(key, value):
    if key == "mode":
        return type(value) is str and value in MODES
    return (
        key in NUMBERS
        and type(value) in (int, float, bool)
        and (-1_000_000_000 if key in SIGNED else 0) <= value <= 1_000_000_000
    )


def safe_fields(payload):
    return {
        key: int(value) if type(value) is bool else value
        for key, value in payload.items()
        if valid_field(key, value)
    }
