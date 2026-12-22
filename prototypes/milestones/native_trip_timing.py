"""Human-readable timing for Trip lab. Never serialize this view into a receipt."""

from dataclasses import dataclass

from native_day_study import STEPS


def clock(tick: int) -> str:
    day, offset = divmod(tick, STEPS * 86400)
    hours, rest = divmod(offset, STEPS * 3600)
    minutes, rest = divmod(rest, STEPS * 60)
    prefix = f"D+{day} " if day else ""
    return f"{prefix}{hours:02}:{minutes:02}:{rest / STEPS:05.2f}"


def duration(steps: int) -> str:
    minutes, seconds = divmod(steps, STEPS * 60)
    return f"{minutes}m {seconds / STEPS:05.2f}s"


@dataclass(frozen=True)
class TripTiming:
    events: tuple[tuple[str, str], ...]
    intervals: tuple[tuple[str, str], ...]
    outcome: str

    @classmethod
    def completed(cls, stats: dict):
        """Only for a verified complete trip. The exit movement counts in full."""
        arrival = stats["exit_tick"] + 1
        entry = stats["admit_tick"]
        return cls(
            _events(stats["request_tick"], entry, arrival),
            _intervals(
                stats["offmap_steps"],
                arrival - entry,
                stats["travel_steps"],
                stats["stopped_steps"],
            ),
            "Whole trip · Arrived",
        )

    @classmethod
    def waiting(cls, desired: int, cutoff: int):
        """An explicit pending observation, never inferred from missing records."""
        return cls(
            _events(desired, None, None),
            _intervals(None, None, None, None),
            f"Unserved at cutoff · Wait so far {_elapsed(cutoff - desired)}",
        )


def _events(desired: int, entry: int | None, arrival: int | None):
    return tuple(
        (label, "Unset" if tick is None else f"{clock(tick)} · {tick:,}")
        for label, tick in (
            ("Desired departure time", desired),
            ("Actual departure time (entry)", entry),
            ("Arrival time", arrival),
        )
    )


def _elapsed(steps: int) -> str:
    return f"{steps:,} {'step' if steps == 1 else 'steps'} · {duration(steps)}"


def _intervals(delay, network, elapsed, stopped):
    return tuple(
        (label, "Unset" if steps is None else _elapsed(steps))
        for label, steps in (
            ("Departure delay (before entry)", delay),
            ("Time in the network", network),
            ("Elapsed time from desired departure", elapsed),
            ("Stopped time on the road (within network)", stopped),
        )
    )
