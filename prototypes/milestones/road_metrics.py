"""Read-only road measurements from committed physical movement samples.

Each vehicle belongs to the road containing its nose. Speed is the mean of
on-map vehicle speeds across the latest sixty substeps, including zeroes.
Wait is stopped vehicle-ticks; off-map admission wait is counted separately.
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from corridor import PATHS
from motion import STEPS, Sample


@dataclass(frozen=True)
class RoadReading:
    onmap: int = 0
    stopped: int = 0
    speed: float | None = None
    wait: float = 0.0
    completed: int = 0


@dataclass(frozen=True)
class Reading:
    tick: int
    substep: int
    roads: Mapping[str, RoadReading]
    wait: float = 0.0
    offmap_wait: float = 0.0
    completed: int = 0


class TrafficStats:
    """Accumulate one whole tick once, exposing immutable substep snapshots."""

    def __init__(self, seed):
        self.seed = seed
        self._demand = []
        self._tick = 0
        self._visits = {}
        self._finished = set()
        self._wait = dict.fromkeys(PATHS, 0)
        self._completed = dict.fromkeys(PATHS, 0)
        self._outside = 0
        self._recent = deque()
        self._speed = dict.fromkeys(PATHS, 0)
        self._count = dict.fromkeys(PATHS, 0)
        self.current = self._reading(0, 0, Sample({}, 0, ()))

    @property
    def demand(self):
        """Seed and exact tick/entrant identities, independent of delivery order."""
        return self.seed, tuple(self._demand)

    def _reading(self, tick, substep, sample):
        counts = dict.fromkeys(PATHS, 0)
        stopped = dict.fromkeys(PATHS, 0)
        for road, body in sample.bodies.values():
            counts[road] += 1
            stopped[road] += body.speed == 0
        roads = MappingProxyType(
            {
                road: RoadReading(
                    counts[road],
                    stopped[road],
                    self._speed[road] / self._count[road]
                    if self._count[road]
                    else None,
                    self._wait[road] / STEPS,
                    self._completed[road],
                )
                for road in PATHS
            }
        )
        return Reading(
            tick,
            substep,
            roads,
            (sum(self._wait.values()) + self._outside) / STEPS,
            self._outside / STEPS,
            len(self._finished),
        )

    def record(self, tick, frames, arrivals):
        """Measure frames 1..STEPS; frame 0 only supplies the initial snapshot.

        Departures in motion samples are cumulative within their city tick.
        Deduplicate them, crediting every observed road only at bridge exit.
        Empty frames cover the initial, unconnected map with no admitted trips.
        """
        if tick != self._tick + 1:
            raise ValueError("metrics require consecutive ticks, each recorded once")
        arrivals = tuple(arrivals)
        if not frames:
            if arrivals or self._visits:
                raise ValueError("movement frames are required for admitted traffic")
            frames = [Sample({}, 0, ())] * (STEPS + 1)
        if len(frames) != STEPS + 1:
            raise ValueError("metrics require every substep including frame zero")
        readings = []
        for substep, sample in enumerate(frames):
            for ident, (road, _) in sample.bodies.items():
                self._visits.setdefault(ident, set()).add(road)
            for trip in sample.departures:
                if trip.id not in self._finished:
                    for road in self._visits.pop(trip.id, ()):
                        self._completed[road] += 1
                    self._finished.add(trip.id)
            if substep:
                speeds = dict.fromkeys(PATHS, 0)
                counts = dict.fromkeys(PATHS, 0)
                for road, body in sample.bodies.values():
                    speeds[road] += body.speed
                    counts[road] += 1
                    self._wait[road] += body.speed == 0
                self._outside += sample.outside
                self._recent.append((speeds, counts))
                for road in PATHS:
                    self._speed[road] += speeds[road]
                    self._count[road] += counts[road]
                if len(self._recent) > 5 * STEPS:
                    expired_speeds, expired_counts = self._recent.popleft()
                    for road in PATHS:
                        self._speed[road] -= expired_speeds[road]
                        self._count[road] -= expired_counts[road]
            readings.append(self._reading(tick, substep, sample))
        self._tick = tick
        self._demand.append((tick, tuple(sorted(arrivals))))
        self.current = readings[-1]
        return readings
