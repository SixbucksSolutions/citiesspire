"""Stable guidance cohorts sharing the physical warning experiment.

All demand trips can subscribe. A single report made after tick 28 is valid
at the fork during ticks 29 through 36; route commitments survive its expiry.
Adoption levels are test assumptions. See ../../docs/traffic.md and
../../CREDITS.md for the distinction between using an app and taking advice.
"""

from dataclasses import dataclass
from hashlib import blake2s

from detour import Decision, Observation, stock
from incident import demand
from traffic import RUN_LENGTH
from warning import EARLY_TICK, WarningFlow, make_city

__all__ = ["AdoptionDecision", "AdoptionFlow", "make_city"]


@dataclass(frozen=True)
class AdoptionDecision:
    slot: int
    tick: int
    guided: bool
    warned: bool
    original: str
    route: str
    reason: str


class AdoptionFlow(WarningFlow):
    """Choose each trip's route once, with nested seeded subscription cohorts."""

    def __init__(self, seed=42, dispatch=None, *, percent=0, policy=stock):
        if type(percent) is not int or percent not in (0, 30, 100):
            raise ValueError("percent must be 0, 30 or 100")
        super().__init__(seed, dispatch, policy=policy)
        self.percent = percent
        self.decisions = {}
        trips = tuple(
            t for tick in range(1, RUN_LENGTH + 1) for t in demand(seed, tick)
        )
        ranked = sorted(
            trips,
            key=lambda t: (
                blake2s(f"guidance-v1/{seed}/{t.slot}".encode()).digest(),
                t.slot,
            ),
        )
        self.guided_ids = frozenset(t.id for t in ranked[: len(trips) * percent // 100])

    def advance(self, eligible, *, select, roads, capacity):
        if self.automatic_closure and self.tick == EARLY_TICK:
            self.warn(EARLY_TICK)
        return super().advance(eligible, select=select, roads=roads, capacity=capacity)

    def assign_routes(self, eligible):
        for trip in eligible:
            if trip.id in self.decisions:
                continue
            guided = trip.id in self.guided_ids
            warned = bool(
                guided
                and self.report_tick == EARLY_TICK
                and self.reported_block
                and EARLY_TICK < self.tick <= 36
            )
            original = "surface" if trip.slot % 8 == 0 else "freeway"
            choice = Decision(original, "original route")
            if guided and original == "freeway":
                observation = Observation(
                    trip.id,
                    trip.slot,
                    self.tick,
                    EARLY_TICK if warned else None,
                    warned,
                    len(self.surface),
                    len(self.freeway.bodies),
                )
                selected = self.policy(observation)
                if not isinstance(selected, Decision):
                    raise TypeError("policy must return a Decision")
                choice = Decision(selected.route, selected.reason)
            self.decisions[trip.id] = AdoptionDecision(
                trip.slot,
                self.tick,
                guided,
                warned,
                original,
                choice.route,
                choice.reason,
            )
        return tuple(t for t in eligible if self.decisions[t.id].route == "surface")
