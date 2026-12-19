"""Pure conditional route estimates from the currently published city bulletin.

Use at most the current or next green at this junction. No later phases
are invented. Revert to observed segment times outside the local horizon.
"""

import math
from typing import TypeGuard

from corridor import LENGTHS
from motion import STEPS

HEADWAY = 0.5
ROADS = ("freeway", "surface")


def _positive(value: object) -> TypeGuard[int | float]:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    )


def _base(segment, road):
    """Exclude observed stop-line waits before adding the projected delay.

    Prefer explicitly stop-adjusted running time, then nonzero movement speed.
    Legacy all-sample speed and completed travel time include signal stops and
    cannot separate those stops from congestion, so fall back to car free flow.
    Speeds are map pixels/substep; estimates are city ticks.
    """
    running = getattr(segment, "running_ticks", None)
    if _positive(running):
        return float(running)
    speed = getattr(segment, "moving_speed", None)
    running_speed = speed if _positive(speed) else (6 if road == "surface" else 11)
    return LENGTHS[road] / (running_speed * STEPS)


def _wait(eta, segment, bulletin, queued):
    """Bound the forecast to one advertised service opportunity, at two exits/tick."""
    if bulletin.green == segment.road:
        start = 0
        end = bulletin.min_remaining
        if bulletin.max_remaining is not None:
            end = (end + bulletin.max_remaining) / 2
    else:
        lower, upper = segment.next_green
        if lower is None or upper is None:
            return None
        start = (lower + upper) / 2
        end = start + bulletin.minimum_green
    crossing = max(eta, start + queued * HEADWAY)
    return crossing - eta if crossing < end else None


def score(observation, *, local=True):
    """A missing wait means no usable signal prediction, distinct from zero wait."""
    bulletin = observation.city_feed
    segments = {s.road: s for s in bulletin.segments} if bulletin else {}
    result = {}
    for road in ROADS:
        segment = segments.get(road)
        base = _base(segment, road)
        wait = None
        queued = 0
        if local and bulletin and bulletin.tick == observation.tick and segment:
            queued = sum(
                d.waiting
                for d in bulletin.detectors
                if d.lane == road or d.lane.startswith(road + "_")
            )
            wait = _wait(base, segment, bulletin, queued)
        observed = (
            segment.travel_ticks
            if segment and _positive(segment.travel_ticks)
            else base
        )
        result[road] = {
            "base": base,
            "wait": wait,
            "observed": observed,
            "total": base + wait if wait is not None else observed,
            "queued": queued,
        }
    return result
