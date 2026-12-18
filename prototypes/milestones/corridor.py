"""Shared schematic centerlines, measured in logical map pixels."""

import math
from itertools import pairwise

# Map pixels, measured from the upper left. The colored routes are schematic.
JUNCTION = (609, 443)
LANDING = (700, 223)
US101 = [
    (678, 768),
    (682, 708),
    (699, 659),
    (681, 616),
    (673, 560),
    (650, 511),
    (637, 477),
    JUNCTION,
]
I280 = [(443, 768), (441, 716), (429, 644), (446, 594), (483, 566), (510, 531)]
BRIDGE = [
    LANDING,
    (739, 176),
    (778, 109),
    (796, 90),
    (806, 76),
    (849, 79),
    (914, 95),
    (960, 95),
]
LINKS = {
    "surface": [
        JUNCTION,
        (585, 418),
        (585, 361),
        (569, 344),
        (569, 315),
        (607, 277),
        (650, 277),
        LANDING,
    ],
    "freeway": [JUNCTION, (621, 391), (643, 348), (661, 322), (672, 261), LANDING],
    "ramp": [I280[-1], (535, 510), (581, 491), JUNCTION],
}

PATHS = {
    "us101": US101,
    "i280": I280 + LINKS["ramp"][1:],
    "surface": LINKS["surface"],
    "freeway": LINKS["freeway"],
    "bridge": BRIDGE,
}
LENGTHS = {
    key: round(sum(math.dist(a, b) for a, b in pairwise(path)))
    for key, path in PATHS.items()
}


def position(path, progress):
    """Interpolate a point along the centerline."""
    distance = progress * sum(math.dist(a, b) for a, b in pairwise(path))
    for a, b in pairwise(path):
        length = math.dist(a, b)
        if distance <= length:
            ratio = distance / length
            return (a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio)
        distance -= length
    return path[-1]


def on_road(road, distance, previous, lateral=None):
    if distance < 0 and previous:
        road = previous
        distance += LENGTHS[road]
    x, y = position(PATHS[road], max(0, distance) / LENGTHS[road])
    if lateral is None:
        return x, y
    # The incident map has two lanes with centers eleven logical pixels apart.
    a, b = on_road(road, distance - 4, None)
    c, d = on_road(road, distance + 4, None)
    offset = (lateral - 0.5) * 11 / max(1, math.hypot(c - a, d - b))
    return x - (d - b) * offset, y + (c - a) * offset
