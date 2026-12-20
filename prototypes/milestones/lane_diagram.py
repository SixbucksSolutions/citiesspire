"""Shared display geometry. Distances along a route always come from the engine."""


def ramp_offset(station, split, length, height):
    """Ease sideways between two level roads without moving the split upstream."""
    if length <= 0:
        raise ValueError("A drawn ramp bend needs a positive length")
    t = max(0, min(1, (station - split) / length))
    return height * t**2 * (3 - 2 * t)
