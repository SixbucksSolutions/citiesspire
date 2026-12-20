"""Display-only fork geometry shared by route recordings.

Station and lateral position stay authoritative simulation coordinates. The
surface road separates only after the fork, then converges through the rejoin.
"""

from diversion_flow import FORK, RECEIVER, RETURN
from lane_diagram import ramp_offset

BEND = 60
KNOTS = (*range(FORK, FORK + BEND + 1, 5), *range(RETURN, RECEIVER + 1, 5))
ROAD = "#294756"


def route_pitch(station, pitch):
    """Separate branches at 230; converge during the legal return, 350–500."""
    if station <= RETURN:
        return pitch + ramp_offset(station, FORK, BEND, 45)
    return ramp_offset(RECEIVER - station, 0, RECEIVER - RETURN, pitch + 45)


def route_y(station, lateral, top, pitch):
    return top + lateral / 24 * route_pitch(station, pitch)


def ribbon(
    window, project, start, end, lateral, top, pitch, half, color, *, outline=""
):
    """Project road/vehicle/highlight edges through the same station geometry."""
    positions = [start, *(s for s in KNOTS if start < s < end), end]
    points = [
        (project(s), route_y(s, lateral, top, pitch) - half) for s in positions
    ] + [
        (project(s), route_y(s, lateral, top, pitch) + half)
        for s in reversed(positions)
    ]
    window.view.create_polygon(
        *(window.px(v) for point in points for v in point),
        fill=color,
        outline=outline,
        width=window.px(3) if outline else 0,
    )
