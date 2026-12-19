"""Two-lane experiment with an original alternating stop-and-go rule.

For lane-change incentives and field validation see Schakel, Knoop and
van Arem (https://doi.org/10.3141/2316-06) and ../../CREDITS.md. This
prototype uses fixed reservations and has no field calibration.
"""

from collections import deque
from dataclasses import dataclass
from hashlib import blake2s

from corridor import LENGTHS
from motion import GAP, PROFILES, STEPS, Body, Sample
from traffic import City
from turn import MODELS, Model, TurnGraph, Vehicle

BLOCK_START = 170
BLOCK_END = 225
MERGE = BLOCK_START - 35
HOLD = MERGE - 22


def inline(work, inputs):
    return work(inputs)


def demand(seed, tick, *, dispatch=inline):
    """Three trips per two ticks, including a reproducible freight share."""

    def generate(slots):
        return [
            Vehicle.seeded(
                seed,
                slot,
                "us101",
                "truck"
                if blake2s(f"{seed}/{slot}".encode(), digest_size=1).digest()[0] < 85
                else "car",
            )
            for slot in slots
        ]

    return tuple(
        sorted(
            dispatch(generate, range(tick * 2, tick * 2 + 1 + tick % 2)),
            key=lambda trip: trip.slot,
        )
    )


def motion_proposals(inputs):
    """Propose unconstrained motion and its braking horizon independently."""
    results = []
    for body, road in inputs:
        proposal = body.move(LENGTHS[road], road)
        braking = PROFILES[body.trip.kind].braking
        horizon = sum(range(proposal.speed, 0, -braking))
        results.append((body.trip.id, (proposal, horizon)))
    return results


def proposed_move(proposal, body, limit, road):
    new, horizon = proposal
    if limit - body.front >= horizon and new.front <= limit:
        return new
    return body.move(limit, road)


def incident_models():
    """Return the built-in registry used to construct and restore this demo."""
    return dict(
        MODELS, incident_demand=Model("demand", ("seed", "tick"), demand, batched=True)
    )


def make_city(seed=42, *, include_surface=False):
    original = TurnGraph.load()
    nodes = original.definition()
    nodes["demand"] = ["incident_demand", "seed", "tick"]
    city = City(seed, TurnGraph(nodes, incident_models()), interactive=True)
    if include_surface:
        city.build("surface")
    city.build("freeway")
    return city


@dataclass(frozen=True)
class LaneBody(Body):
    lane: int = 0
    lateral: float = 0.0


@dataclass(frozen=True)
class IncidentSample(Sample):
    blocked: bool = False
    merges: int = 0
    grant: str | None = None


def stopping(body):
    return sum(range(body.speed, 0, -PROFILES[body.trip.kind].braking))


class IncidentFlow:
    """A reserved merge throat alternates lanes while both have waiting heads.

    A closure request first lets committed traffic clear. Stopping gates are
    introduced only outside each vehicle's braking envelope. A turning vehicle
    reserves both lanes until its lateral movement is complete.
    """

    def __init__(self, dispatch=None):
        self.dispatch = inline if dispatch is None else dispatch
        self.bodies = []
        self.frames = []
        self.requested = False
        self.blocked = False
        self.merges = 0
        self._turn = 1
        self._grant = None
        self._admission = 0
        self._held = set()

    def set_blocked(self, blocked):
        self.requested = bool(blocked)

    def initial_sample(self):
        return IncidentSample({}, 0, (), self.blocked, self.merges)

    def snapshot(self, pending, finished):
        return IncidentSample(
            {b.trip.id: ("freeway", b) for b in self.bodies},
            len(pending),
            tuple(finished),
            self.blocked,
            self.merges,
            self._grant,
        )

    def _prepare(self):
        if not self.requested:
            self.blocked = False
            self._held.clear()
            granted = next((b for b in self.bodies if b.trip.id == self._grant), None)
            if granted is None or granted.lateral in (0, 1):
                self._grant = None
            return
        if self.blocked:
            return
        # Heads stopped exactly at HOLD are safely outside the reserved throat.
        # Include the whole downstream body, not merely its nose.
        clear = all(
            not (b.lane == 1 and b.front > HOLD and b.rear <= BLOCK_END)
            and not (b.lane == 0 and b.front > HOLD and b.rear <= MERGE + GAP)
            and (b.front > HOLD or stopping(b) <= HOLD - b.front)
            for b in self.bodies
        )
        if clear:
            self.blocked = True

    def _choose(self):
        if self._grant is not None:
            granted = next((b for b in self.bodies if b.trip.id == self._grant), None)
            if granted is None or (
                granted.lane == 0
                and granted.lateral == 0
                and granted.rear > MERGE + GAP
            ):
                self._grant = None
            else:
                return
        if not self.blocked:
            return
        heads = {}
        for b in self.bodies:
            if b.front <= MERGE and b.lane not in heads:
                heads[b.lane] = b
        candidates = {
            lane: b for lane, b in heads.items() if b.front >= HOLD - 2 and b.speed == 0
        }
        if not candidates:
            return
        lane = self._turn if self._turn in candidates else min(candidates)
        winner = candidates[lane]
        # A previous vehicle must leave enough longitudinal room for a turn.
        if any(
            b.lane == 0 and b.front > MERGE and b.rear < MERGE + GAP
            for b in self.bodies
        ):
            return
        self._grant = winner.trip.id
        self._turn = 1 - lane

    def advance(self, eligible, *, select, roads, capacity):
        present = {b.trip.id for b in self.bodies}
        pending = deque(t for t in eligible if t.id not in present)
        finished = []
        self.frames = [self.snapshot(pending, finished)]
        for _ in range(STEPS):
            self.bodies.sort(key=lambda b: (-b.front, b.trip.slot))
            self._prepare()
            self._choose()
            proposals = dict(
                self.dispatch(
                    motion_proposals, tuple((b, "freeway") for b in self.bodies)
                )
            )
            moved = []
            for b in self.bodies:
                limit = LENGTHS["freeway"] - 1
                if (
                    len(finished) < min(2, capacity)
                    and proposed_move(
                        proposals[b.trip.id], b, LENGTHS["freeway"], "freeway"
                    ).front
                    == LENGTHS["freeway"]
                ):
                    limit += 1
                occupied = {0, 1} if 0 < b.lateral < 1 else {b.lane}
                for leader in moved:
                    leader_lanes = {0, 1} if 0 < leader.lateral < 1 else {leader.lane}
                    if occupied & leader_lanes:
                        limit = min(limit, leader.rear - GAP)
                grant = b.trip.id == self._grant
                gating = self.blocked or self._grant is not None
                preparing = (
                    self.requested
                    and not self.blocked
                    and (
                        b.trip.id in self._held
                        or (b.front <= HOLD and stopping(b) <= HOLD - b.front)
                    )
                )
                if preparing:
                    self._held.add(b.trip.id)
                if gating and b.front <= MERGE and not grant or preparing:
                    limit = min(limit, HOLD)
                if self.blocked and b.lane == 1 and b.front <= MERGE and b.lateral == 1:
                    limit = min(limit, MERGE)
                lateral = b.lateral
                lane = b.lane
                if (
                    grant
                    and lane == 1
                    and (b.lateral < 1 or (b.front == MERGE and b.speed == 0))
                ):
                    lateral = max(0.0, lateral - 0.25)
                    if lateral == 0:
                        lane = 0
                        self.merges += 1
                if grant and b.lane == 1 and lateral < 1:
                    limit = min(limit, BLOCK_START - 1)
                new = proposed_move(
                    proposals[b.trip.id], b, max(b.front, limit), "freeway"
                )
                result = LaneBody(new.trip, new.front, new.speed, None, lane, lateral)
                if result.front == LENGTHS["freeway"]:
                    finished.append(result.trip)
                else:
                    moved.append(result)
            self.bodies = moved
            if pending:
                trip = pending[0]
                length = PROFILES[trip.kind].length
                choices = [self._admission % 2, 1 - self._admission % 2]
                for lane in choices:
                    if all(
                        b.rear >= length + GAP
                        for b in self.bodies
                        if b.lane == lane or 0 < b.lateral < 1
                    ):
                        self.bodies.append(
                            LaneBody(
                                pending.popleft(), length, 0, None, lane, float(lane)
                            )
                        )
                        self._admission += 1
                        break
            self.frames.append(self.snapshot(pending, finished))
        return tuple(finished)
