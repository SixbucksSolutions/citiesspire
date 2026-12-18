"""Public, synchronous policy boundary for the marked driver's legal fork.

Counts are visible vehicles already on each link immediately before the fork
tick moves. They exclude outside waiting trips. The report is remembered
information, not a query of the current incident or future travel times.
"""

from dataclasses import dataclass

from city_feed import Bulletin


@dataclass(frozen=True)
class Observation:
    vehicle_id: str
    slot: int
    tick: int
    report_tick: int | None
    known_blocked: bool
    surface_count: int
    freeway_count: int
    city_feed: Bulletin | None = None


@dataclass(frozen=True)
class Decision:
    route: str
    reason: str

    def __post_init__(self):
        if not isinstance(self.route, str) or self.route not in ("freeway", "surface"):
            raise ValueError("policy route must be freeway or surface")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("policy reason must be a nonempty string")


def stock(observation: Observation) -> Decision:
    """Divert only on a blockage report received before the fork."""
    if (
        observation.known_blocked
        and observation.report_tick is not None
        and observation.report_tick < observation.tick
    ):
        return Decision("surface", "timely blockage report")
    return Decision("freeway", "no timely blockage report")
