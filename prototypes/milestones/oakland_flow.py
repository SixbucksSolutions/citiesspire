"""Fixed-route Oakland traffic, with shared-space headway at both lane reductions."""

from bisect import bisect_right
from math import inf

from choice_flow import GAP, Body, following_speed
from oakland_network import BYPASS
from shore_probes import Polyline
from sim_identity import creation

# Each route is pinned via its physical plaza or exit lane. Distances and
# starts are synthetic. The two EB vehicles share L_E4 before diverging.
# Keep headway while the two branch centerlines are still separating.
# Synthetic length beyond the fork, measured to the leader's rear.
FORK_CLEARANCE = 100
DEMAND = (
    ("east.gain.5", "car", 0),
    ("east.gain.4", "truck", 280),
    ("west.plaza.6", "car", 0),
    ("west.plaza.7", "car", 0),
    ("west.plaza.4", "car", 0),
    ("west.plaza.15", "car", 45),
    ("west.plaza.14", "car", 45),
    (BYPASS, "car", 90),
    ("west.plaza.17", "car", 0),
)


class Probe(Polyline):
    def __init__(self, shore, index, seed=42, *, kind="car", initial=0):
        route = shore.routes[index]
        self.sections = shore.route(route["path"])
        self.points = tuple(tuple(p) for p in route["points"])
        self.measure()
        self.length = self.offsets[-1]
        self.starts = {}
        self.tapers = {}
        i = 0
        for section in self.sections:
            self.starts[section.key] = self.offsets[i]
            if section.role in ("meter", "plaza", "bypass"):
                # Protect the shared envelope from the start of each taper.
                station = 1500 if section.role == "meter" else 1750
                self.tapers[section.key] = self.offsets[
                    i + next(j for j, p in enumerate(section.points) if p[0] == station)
                ]
            i += len(section.points) - 1
        self.seams = tuple(self.starts.values())[1:]
        self.request = {
            **creation(seed, "vehicle", route["id"], created_tick=0, world=shore.world),
            "slot": index,
            "movement": route["id"],
            "direction": route["direction"],
            "path": list(route["path"]),
            "kind": kind,
            "initial_distance": initial,
            "lane": route["lane"],
            "arrival": 0,
        }
        self.body = Body(self.request, route["lane"], x=float(initial))
        self.rows = []
        self.end = 0
        self.outcome = {}
        self.solo = [self.body.x]
        solo = Body(self.request, route["lane"], x=float(initial))
        while solo.x - solo.length < self.length:
            solo.speed = following_speed(solo, inf)
            solo.x += solo.speed
            self.solo.append(solo.x)

    def locate(self, yielding):
        car = self.body
        front = car.x
        rear = front - car.length
        a = bisect_right(self.seams, rear)
        b = bisect_right(self.seams, front)
        current = self.sections[b]
        return {
            "slot": self.request["slot"],
            "id": self.request["id"],
            "kind": self.request["kind"],
            "direction": current.direction,
            "segment": current.role,
            "key": current.key,
            "lane_id": current.id,
            "front": self.point(front),
            "rear": self.point(rear),
            "held": [s.id for s in self.sections[a : b + 1]],
            "distance": round(front, 7),
            "speed": round(car.speed, 7),
            "yielding": yielding,
            "delay": len(self.rows) - (bisect_right(self.solo, front) - 1),
        }

    def advance(self, room):
        body = self.body
        free = following_speed(body, inf)
        body.speed = following_speed(body, room)
        body.x += body.speed
        if body.x - body.length >= self.length:
            self.end = len(self.rows)
            self.outcome = {
                "id": self.request["id"],
                "slot": self.request["slot"],
                "movement": self.request["movement"],
                "exit_step": self.end,
                "travel": self.end,
                "solo": len(self.solo) - 1,
                "delay": self.end - len(self.solo) + 1,
                "yield_steps": sum(v["yielding"] for v in self.rows),
                "status": "completed",
            }
        else:
            self.rows.append(self.locate(body.speed < free))

    def events(self, step):
        if step > self.end:
            return
        row = self.rows[step] if step < self.end else None
        before = self.rows[step - 1] if step else None
        prior = before["held"] if before else []
        held = row["held"] if row else []
        for name, lanes, omit in (("release", prior, held), ("enter", held, prior)):
            for lane in lanes:
                if lane not in omit:
                    yield {"event": name, "id": self.request["id"], "lane_id": lane}
        if row and row["yielding"] and not (before and before["yielding"]):
            yield {"event": "yield", "id": self.request["id"], "at": row["key"]}
        if not row:
            yield {"event": "complete", "id": self.request["id"]}


def clearance(follower, other):
    """Use a common downstream distance for converging strips.

    Both decisions read the same step. The nearer front wins, with stable
    slot as the tie breaker. Before the taper the losing front may still
    approach its own yield line. After it begins, normal following applies.
    """
    shared = [k for k in follower.starts if k in other.starts]
    if not shared:
        return inf
    a, b = follower.body, other.body
    room = inf
    # The same pair can diverge upstream and rejoin after the meters.
    # Check both the common prefix and the remaining common suffix.
    if shared[0] == follower.sections[0].key:
        prefix = 0
        for one, two in zip(follower.sections, other.sections, strict=False):
            if one.key != two.key:
                break
            prefix += 1
        if b.x > a.x and (
            prefix == len(other.sections)
            or b.x - b.length < other.seams[prefix - 1] + FORK_CLEARANCE
        ):
            room = b.x - b.length - GAP - a.x
        shared = shared[prefix:]
    if shared:
        key = shared[0]
        left = follower.starts[key] - a.x
        right = other.starts[key] - b.x
        if (left, follower.request["slot"]) > (right, other.request["slot"]):
            gap = left - right - b.length - GAP
            before = follower.sections[follower.request["path"].index(key) - 1]
            room = min(room, max(gap, follower.tapers[before.key] - a.x))
    return room


def drive(probes):
    """Commit independently proposed speeds from one immutable distance snapshot."""
    for p in probes:
        p.rows.append(p.locate(False))
    for _ in range(2400):
        active = [p for p in probes if not p.end]
        if not active:
            return
        rooms = [
            min((clearance(p, q) for q in active if p is not q), default=inf)
            for p in active
        ]
        for p, room in zip(active, rooms, strict=True):
            p.advance(room)
    raise ValueError("Oakland demand failed to drain")
