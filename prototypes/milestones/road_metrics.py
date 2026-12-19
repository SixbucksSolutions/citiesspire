"""Read-only road measurements from committed physical movement samples.

Each vehicle belongs to the road containing its nose. Speed is the mean of
on-map vehicle speeds across the latest sixty substeps, including zeroes.
Wait is stopped vehicle-ticks; off-map admission wait is counted separately.
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from math import isfinite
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
    def current_tick(self):
        return self._tick

    def export_state(self) -> dict:
        """Versioned data-only checkpoint at a committed tick boundary."""
        return {
            "version": 1,
            "seed": self.seed,
            "tick": self._tick,
            "demand": [[tick, list(ids)] for tick, ids in self._demand],
            "visits": {
                key: sorted(value) for key, value in sorted(self._visits.items())
            },
            "finished": sorted(self._finished),
            "wait": dict(self._wait),
            "completed": dict(self._completed),
            "outside": self._outside,
            "recent": [[dict(s), dict(c)] for s, c in self._recent],
            "speed": dict(self._speed),
            "count": dict(self._count),
            "current": {
                "tick": self.current.tick,
                "substep": self.current.substep,
                "roads": {
                    road: asdict(value) for road, value in self.current.roads.items()
                },
                "wait": self.current.wait,
                "offmap_wait": self.current.offmap_wait,
                "completed": self.current.completed,
            },
        }

    def restore_state(self, state) -> None:
        """Restore JSON data without accepting unknown road names or fields."""

        def number(value, integer=False):
            if (
                type(value) not in ((int,) if integer else (int, float))
                or value < 0
                or not isfinite(value)
            ):
                raise ValueError("invalid metrics number")
            return value

        def road_map(value, integer=False):
            if not isinstance(value, dict) or set(value) != set(PATHS):
                raise ValueError("invalid metrics roads")
            return {road: number(value[road], integer) for road in PATHS}

        def identities(value):
            if (
                not isinstance(value, list)
                or any(type(key) is not str for key in value)
                or len(set(value)) != len(value)
            ):
                raise ValueError("invalid trip identities")
            return value

        if (
            not isinstance(state, dict)
            or set(state) != set(self.export_state())
            or type(state["version"]) is not int
            or state["version"] != 1
            or state["seed"] != self.seed
        ):
            raise ValueError("incompatible metrics checkpoint")
        tick = number(state["tick"], True)
        demand = []
        for expected, entry in enumerate(state["demand"], 1):
            if (
                not isinstance(entry, list)
                or len(entry) != 2
                or type(entry[0]) is not int
                or entry[0] != expected
            ):
                raise ValueError("invalid demand history")
            demand.append((expected, tuple(identities(entry[1]))))
        if len(demand) != tick:
            raise ValueError("incomplete demand history")
        visits = {}
        for key, roads in state["visits"].items():
            if (
                type(key) is not str
                or not isinstance(roads, list)
                or any(road not in PATHS for road in roads)
            ):
                raise ValueError("invalid visit")
            visits[key] = set(roads)
        finished = set(identities(state["finished"]))
        if finished.intersection(visits):
            raise ValueError("finished trip still pending")
        recent = deque()
        for entry in state["recent"]:
            if not isinstance(entry, list) or len(entry) != 2:
                raise ValueError("invalid speed window")
            recent.append((road_map(entry[0]), road_map(entry[1], True)))
        if len(recent) != min(tick * STEPS, 5 * STEPS):
            raise ValueError("incomplete speed window")
        values = {
            name: road_map(state[name], True) for name in ("wait", "completed", "count")
        }
        values["speed"] = road_map(state["speed"])
        for name, index in (("speed", 0), ("count", 1)):
            if any(
                values[name][road] != sum(entry[index][road] for entry in recent)
                for road in PATHS
            ):
                raise ValueError("inconsistent speed window")
        outside = number(state["outside"], True)
        current = state["current"]
        if (
            not isinstance(current, dict)
            or set(current)
            != {"tick", "substep", "roads", "wait", "offmap_wait", "completed"}
            or current["tick"] != tick
            or current["substep"] != (STEPS if tick else 0)
        ):
            raise ValueError("invalid current reading")
        if not isinstance(current["roads"], dict) or set(current["roads"]) != set(
            PATHS
        ):
            raise ValueError("invalid reading roads")
        readings = {}
        for road, entry in current["roads"].items():
            if not isinstance(entry, dict) or set(entry) != {
                "onmap",
                "stopped",
                "speed",
                "wait",
                "completed",
            }:
                raise ValueError("invalid road reading")
            for key in ("onmap", "stopped", "completed"):
                number(entry[key], True)
            number(entry["wait"])
            if entry["speed"] is not None:
                number(entry["speed"])
            readings[road] = RoadReading(**entry)
        for key in ("wait", "offmap_wait", "completed"):
            number(current[key], key == "completed")
        reading = Reading(
            tick,
            current["substep"],
            MappingProxyType(readings),
            current["wait"],
            current["offmap_wait"],
            current["completed"],
        )
        self._tick, self._demand, self._visits = tick, demand, visits
        self._finished, self._recent, self._outside = finished, recent, outside
        self._wait, self._completed = values["wait"], values["completed"]
        self._speed, self._count, self.current = (
            values["speed"],
            values["count"],
            reading,
        )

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
