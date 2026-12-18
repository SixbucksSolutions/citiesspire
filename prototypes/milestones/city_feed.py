"""Current segment measurements and traffic signal forecasts for Connected Roads.

Time-to-green is inspired by Audi and Traffic Technology Services' work in
Düsseldorf (https://www.audi-mediacenter.com/en/press-releases/audi-networks-with-traffic-lights-in-duesseldorf-12516).
This independent model uses only local observations. See ../../CREDITS.md.
"""

from collections import deque
from dataclasses import dataclass

from corridor import LENGTHS
from motion import STEPS

ROADS = ("freeway", "surface")
WINDOW = 5


@dataclass(frozen=True)
class Segment:
    road: str
    speed: float | None
    travel_ticks: float | None
    completed: int
    light: str
    next_green: tuple[int | None, int | None]
    running_ticks: float | None = None
    moving_speed: float | None = None


@dataclass(frozen=True)
class Detector:
    lane: str
    waiting: int
    detected: bool


@dataclass(frozen=True)
class Bulletin:
    tick: int
    measured_through: int
    segments: tuple[Segment, ...]
    detectors: tuple[Detector, ...]
    green: str | None
    min_remaining: int
    max_remaining: int | None
    reason: str
    minimum_green: int = 3


class Measurements:
    """Aggregate prior movement samples and completed on-road transits only."""

    def __init__(self):
        self.history = deque(maxlen=WINDOW)
        self.entries = {}

    def observe(self, tick, frames):
        speeds = {road: [] for road in ROADS}
        durations = {road: [] for road in ROADS}
        for step, frame in enumerate(frames[1:], 1):
            now = (tick - 1) * STEPS + step
            for ident, (road, body) in frame.bodies.items():
                speeds[road].append(body.speed)
                self.entries.setdefault(ident, (road, now, 0))
                if body.speed == 0 and body.front >= LENGTHS[road] - 100:
                    segment, start, held = self.entries[ident]
                    self.entries[ident] = (segment, start, held + 1)
            for trip in frame.departures:
                entry = self.entries.pop(trip.id, None)
                # Departures repeat in later samples of this tick.
                if entry is not None:
                    road, start, held = entry
                    durations[road].append((now - start, now - start - held))
        self.history.append((speeds, durations))

    def bulletin(self, signal):
        segments = []
        for road in ROADS:
            speeds = [v for batch, _ in self.history for v in batch[road]]
            trips = [v for _, batch in self.history for v in batch[road]]
            moving = [v for v in speeds if v > 0]
            segments.append(
                Segment(
                    road,
                    sum(speeds) / len(speeds) if speeds else None,
                    sum(t for t, _ in trips) / (len(trips) * STEPS) if trips else None,
                    len(trips),
                    "green" if signal["green"] == road else "red",
                    tuple(signal["next_green"][road]),
                    sum(t for _, t in trips) / (len(trips) * STEPS) if trips else None,
                    sum(moving) / len(moving) if moving else None,
                )
            )
        detectors = tuple(
            Detector(lane, info["waiting"], info["detected"])
            for lane, info in signal["lanes"].items()
        )
        return Bulletin(
            signal["tick"],
            signal["tick"] - 1,
            tuple(segments),
            detectors,
            signal["green"],
            signal["min_remaining"],
            signal["max_remaining"],
            signal["reason"],
            signal["minimum_green"],
        )


def driver_forecast(road, body, others, signal, blocked):
    """Estimate earliest possible arrival and avoid a promise about traffic ahead."""
    lane = getattr(body, "lateral", 0)
    distance = LENGTHS[road] - body.front
    ahead = sum(
        leader.front > body.front and abs(getattr(leader, "lateral", 0) - lane) < 1
        for leader in others
    )
    moving = body
    elapsed = 0
    while moving.front < LENGTHS[road]:
        moving = moving.move(LENGTHS[road], road)
        elapsed += 1
    eta = elapsed / STEPS
    if signal["green"] != road:
        outlook = "Waiting for green"
    elif signal["max_remaining"] is not None and eta > signal["max_remaining"]:
        outlook = "Unlikely this green"
    elif ahead or blocked:
        outlook = "Traffic ahead"
    elif eta <= signal["min_remaining"]:
        outlook = "Fits minimum green"
    else:
        outlook = "Depends on extension"
    return {
        "slot": body.trip.slot,
        "road": road,
        "lane": lane,
        "distance": distance,
        "ahead": ahead,
        "eta": eta,
        "outlook": outlook,
    }
