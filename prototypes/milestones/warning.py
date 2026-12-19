"""Matched reports at a single legal fork, using the incident merge model.

Both links end at the bridge entrance; their crossing budget is shared. Time
from the fork includes admission waiting. Our simplified one-report rule
uses the navigation design and research credited in ../../CREDITS.md.
"""

from collections import deque

from corridor import LENGTHS
from detour import Decision, Observation, stock
from incident import (
    IncidentFlow,
    IncidentSample,
    inline,
    motion_proposals,
    proposed_move,
)
from incident import make_city as incident_city
from motion import GAP, PROFILES, STEPS, Body
from signals import ActuatedSignal
from turn import vehicle_id

EARLY_TICK = 28
FORK_TICK = 30
LATE_TICK = 32


def make_city(seed=42):
    return incident_city(seed, include_surface=True)


class WarningFlow:
    """One informed driver, fixed background routes and automatic incident.

    Reports are delivered after the named completed tick. The marked driver
    chooses once, at the start of tick 30; reports never rewrite that choice.
    Background trips divisible by eight use the surface road in both runs.
    """

    target_slot = 60

    def __init__(self, seed=42, dispatch=None, *, automatic_closure=True, policy=stock):
        if not callable(policy):
            raise TypeError("policy must be callable")
        self.policy = policy
        self.observation = None
        self.decision = None
        self.dispatch = inline if dispatch is None else dispatch
        self.automatic_closure = automatic_closure
        self.target_id = vehicle_id(seed, self.target_slot)
        self.route = None
        self.report_tick = None
        self.reported_block = None
        self.arrival_tick = None
        self.departure_tick = None
        self.departure_substep = None
        self.tick = 0
        self.controller: ActuatedSignal | None = None
        self.signal = None
        self.freeway = IncidentFlow(dispatch=self.dispatch)
        self.surface = []
        self.frames = []

    @property
    def blocked(self):
        return self.freeway.blocked

    @property
    def requested(self):
        return self.freeway.requested

    @property
    def merges(self):
        return self.freeway.merges

    def initial_sample(self):
        return IncidentSample({}, 0, (), self.blocked, self.merges)

    def warn(self, tick):
        if tick != self.tick:
            raise ValueError("report must name the most recently completed tick")
        if self.report_tick is None:
            self.report_tick = tick
            self.reported_block = self.blocked

    def assign_routes(self, eligible):
        if self.tick == FORK_TICK and any(t.id == self.target_id for t in eligible):
            self.arrival_tick = self.tick
            self.observation = Observation(
                vehicle_id=self.target_id,
                slot=self.target_slot,
                tick=self.tick,
                report_tick=self.report_tick,
                known_blocked=bool(self.reported_block),
                surface_count=len(self.surface),
                freeway_count=len(self.freeway.bodies),
            )
            decision = self.policy(self.observation)
            if not isinstance(decision, Decision):
                raise TypeError("policy must return a Decision")
            # Revalidate at the boundary even if a callback bypassed construction.
            self.decision = Decision(decision.route, decision.reason)
            self.route = self.decision.route
        surface_trips = tuple(
            t
            for t in eligible
            if (self.route == "surface" if t.id == self.target_id else t.slot % 8 == 0)
        )
        return surface_trips

    def advance(self, eligible, *, select, roads, capacity):
        self.tick += 1
        self.signal = (
            self.controller.advance(
                self.tick, tuple(self.freeway.bodies), tuple(self.surface)
            )
            if self.controller is not None
            else None
        )
        if self.automatic_closure:
            self.freeway.set_blocked(12 < self.tick <= 36)
        surface_trips = self.assign_routes(eligible)
        surface_ids = {t.id for t in surface_trips}
        freeway_trips = tuple(t for t in eligible if t.id not in surface_ids)
        # Give one slot to a surface head that can actually reach the gate.
        reserve = 0
        surface_green = self.signal is None or self.signal["green"] == "surface"
        freeway_green = self.signal is None or self.signal["green"] == "freeway"
        if self.surface and surface_green:
            head = self.surface[0]
            for _ in range(STEPS):
                head = head.move(LENGTHS["surface"], "surface")
                if head.front == LENGTHS["surface"]:
                    reserve = 1
                    break
        freeway_done = self.freeway.advance(
            freeway_trips,
            select=select,
            roads=roads,
            capacity=capacity - reserve if freeway_green else 0,
        )
        present = {b.trip.id for b in self.surface}
        pending = deque(t for t in surface_trips if t.id not in present)
        done = []
        self.frames = []

        def snapshot(index):
            base = self.freeway.frames[index]
            bodies = dict(base.bodies)
            bodies.update({b.trip.id: ("surface", b) for b in self.surface})
            return IncidentSample(
                bodies,
                base.outside + len(pending),
                base.departures + tuple(done),
                base.blocked,
                base.merges,
                base.grant,
            )

        self.frames.append(snapshot(0))
        for index in range(1, STEPS + 1):
            limit = LENGTHS["surface"] - 1
            if (
                len(done) < capacity - len(freeway_done)
                and surface_green
                and self.surface
                and self.surface[0].move(limit + 1, "surface").front == limit + 1
            ):
                limit += 1
            proposals = dict(
                self.dispatch(
                    motion_proposals, tuple((b, "surface") for b in self.surface)
                )
            )
            moved = []
            for body in self.surface:
                new = proposed_move(proposals[body.trip.id], body, limit, "surface")
                limit = new.rear - GAP
                if new.front == LENGTHS["surface"]:
                    done.append(new.trip)
                else:
                    moved.append(new)
            self.surface = moved
            if pending:
                length = PROFILES[pending[0].kind].length
                if not moved or moved[-1].rear >= length + GAP:
                    self.surface.append(Body(pending.popleft(), length, 0))
            self.frames.append(snapshot(index))
        finished = freeway_done + tuple(done)
        if any(t.id == self.target_id for t in finished):
            self.departure_tick = self.tick
            self.departure_substep = next(
                index
                for index, frame in enumerate(self.frames)
                if any(t.id == self.target_id for t in frame.departures)
            )
        return finished
