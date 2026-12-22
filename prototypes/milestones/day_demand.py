"""Synthetic workday departures scaled to annual bridge counts.

Hourly shapes except the two reported directional maxima are invented. AADT is used unchanged as
a demonstrator day; it does not establish a measured weekday or peak capacity.
"""

from dataclasses import dataclass
from random import Random

from sim_identity import creation

DAY = 86400
DIRECTIONS = ("west", "east")
WORLD = "bay-workday"
AADT = 231000
TRUCK_AADT = 5960
DIRECTION_AADT = {"west": 117000, "east": 114000}
# California Department of Transportation, 2024 Traffic Census.
# https://dot.ca.gov/programs/traffic-operations/census
# Toll plaza BACK and SF directional AHEAD alignments. Truck AADT uses
# the BACK leg (2.58%, verification code 00 V). See docs/bay-workday.md.
TRAFFIC_SOURCE = "2024-traffic-volumes-ca-a11y.xlsx: sheet 2 rows 3214, 3205, 3210"
TRUCK_SOURCE = "2024-truck-aadt-a11y.xlsx: sheet 2 row 1573"
PROFILE_SOURCE = "Invented two-peaked workday; not measured hourly traffic"

PEAK_SOURCE = "2024-ca-peak-hours-a11y.xlsx: sheet 2 row 584; HR is hour ending"
PEAK_HOURS = {"west": (4, 9368), "east": (13, 8542)}
# The two maxima were observed on different dates, not one measured workday.
_WEIGHTS = {
    "west": (
        1800,
        1100,
        2000,
        6000,
        0,
        9000,
        8500,
        8000,
        7500,
        7200,
        5800,
        5600,
        5800,
        6200,
        6800,
        7800,
        8500,
        8200,
        6500,
        4700,
        3600,
        2800,
        2300,
        1900,
    ),
    "east": (
        1800,
        1200,
        900,
        900,
        1300,
        2600,
        4800,
        7000,
        7600,
        6200,
        6400,
        7500,
        8000,
        0,
        8500,
        8500,
        8400,
        8300,
        7800,
        6200,
        4500,
        3400,
        2600,
        2100,
    ),
}


def _allocate(total: int, weights: tuple[int, ...]) -> tuple[int, ...]:
    """Largest remainder allocation; earlier entries settle equal remainders."""
    denominator = sum(weights)
    counts = [total * weight // denominator for weight in weights]
    ranked = sorted(
        range(len(weights)), key=lambda i: (-(total * weights[i] % denominator), i)
    )
    for i in ranked[: total - sum(counts)]:
        counts[i] += 1
    return tuple(counts)


def profile(direction: str) -> tuple[int, ...]:
    """Return 24 synthetic hourly counts with an exact directional total."""
    if direction not in DIRECTIONS:
        raise ValueError("Expected west or east")
    hour, count = PEAK_HOURS[direction]
    counts = list(_allocate(DIRECTION_AADT[direction] - count, _WEIGHTS[direction]))
    counts[hour] = count
    return tuple(counts)


@dataclass(frozen=True, slots=True)
class DemandSample:
    """A directional schedule sample. The scenario supplies the path and endpoints."""

    slot: int
    second: int
    truck: bool

    def identity(self, seed: int, direction: str):
        """Identity uses logical direction/ordinal; creation records desired departure."""
        if direction not in DIRECTIONS:
            raise ValueError("Expected west or east")
        return creation(
            seed,
            "vehicle",
            (direction, self.slot),
            created_tick=self.second,
            world=WORLD,
        )


# Compatibility for existing callers of the prototype schedule API.
Request = DemandSample


def demand(seed: int, direction: str) -> tuple[DemandSample, ...]:
    """Stratified seeded arrivals, stable slot order and exact truck allocation.

    Jitter each equal-width arrival stratum within its hour. Integer seconds
    permit ties; ordinal slots settle them. Trucks are sampled without
    replacement across the whole day independently of the arrival jitter.
    """
    if type(seed) is not int:
        raise ValueError("Expected integer seed")
    hours = profile(direction)
    rng = Random(f"{WORLD}:arrivals:{seed}:{direction}")
    trucks_rng = Random(f"{WORLD}:trucks:{seed}:{direction}")
    truck_counts = _allocate(TRUCK_AADT, tuple(DIRECTION_AADT.values()))
    trucks = set(
        trucks_rng.sample(range(sum(hours)), truck_counts[DIRECTIONS.index(direction)])
    )
    result = []
    slot = 0
    for hour, count in enumerate(hours):
        for ordinal in range(count):
            second = hour * 3600 + (ordinal * 3600 + rng.randrange(3600)) // count
            result.append(DemandSample(slot, second, slot in trucks))
            slot += 1
    return tuple(result)
