"""Preview, apply and replay one junction with the same regional demand."""

from dataclasses import dataclass, field, replace

import first_flow
import lane_flow
from first_network import NAMES, example
from lane_controls import MOVEMENTS, Rules, change_path, endpoints
from run_trace import RunTrace

COUNTERS = (
    "completed",
    "successful",
    "unfinished",
    "unserved",
    "missed",
    "waiting",
    "queued",
    "peak",
    "spillback",
    "stops",
    "yields",
)


def movement_name(key):
    a, b = endpoints(key)
    return f"{NAMES[a]} → {NAMES[b]}"


@dataclass(frozen=True)
class Scenario:
    rules: Rules = field(default_factory=Rules)
    blocked: bool = False
    late: bool = False

    def snapshot(self):
        return {**self.rules.snapshot(), "blocked": self.blocked, "late": self.late}

    def run(self, seed, hub):
        return lane_flow.simulate(
            seed, self.rules, hub, blocked=self.blocked, late=self.late
        )


def totals(frame):
    return {key: frame[key] for key in COUNTERS}


def pose(rules, hub, body):
    if body.get("change_from"):
        entry = change_path(hub, body["change_from"], body["in_lane"])
        standard = rules.paths(body["route"], body["in_lane"], hub)[0]

        def point(s):
            if s <= entry.length:
                return entry.at(s)
            return rules.point(
                body["route"],
                body["in_lane"],
                hub,
                standard.length + (s - entry.length),
            )

        return point(body["rear"]), point(body["front"])
    return tuple(
        rules.point(body["route"], body["in_lane"], hub, body[key])
        for key in ("rear", "front")
    )


def preview(rules, requests):
    """Conflicting edits are invalid. Intentional disconnections remain playable."""
    for key in MOVEMENTS:
        inner, outer = (rules.exit_lane(key, i) for i in (1, 2))
        if inner and outer and inner >= outer:
            why = (
                "Both lanes target the same exit."
                if inner == outer
                else "The two paths cross."
            )
            return ("Invalid connection", f"{movement_name(key)}   ·   {why}")
    lost = rules.disconnected()
    if lost:
        n = sum(t["route"] in lost for t in requests)
        extra = f" + {len(lost) - 1} more" if len(lost) > 1 else ""
        return (
            f"{n} of {len(requests)} trips have no route",
            f"Closed   ·   {movement_name(lost[0])}{extra}",
        )
    return (
        "All movements connected",
        "Drivers use the assigned exit until their rear clears.",
    )


def guide_steps(frames, case):
    """Hold on the late decision, an actual crossing and the full-exit test."""
    stops = {}
    for i, frame in enumerate(frames):
        if any(
            v.get("change_from") and v["lane"] == v["in_lane"] and not v["reserved"]
            for v in frame["vehicles"]
        ):
            stops[i] = "change"
            break
    if case.blocked and any(
        k not in case.rules.disconnected() for k in ("us101", "i280")
    ):
        stops[(first_flow.RELEASE_TICK - 1) * first_flow.STEPS] = "full"
    if case.late:
        for i, f in enumerate(frames):
            if f["missed"]:
                stops[i] = "miss"
                break
    # Hold on the probe's clearance. If disconnected, inspect a different truck.
    for probe in (True, False):
        for i, frame in enumerate(frames):
            owner = frame["owner"]
            if owner is None or (probe and owner != 3):
                continue
            v = next(v for v in frame["vehicles"] if v["slot"] == owner)
            if not probe and v["kind"] != "truck":
                continue
            if i + 1 < len(frames) and frames[i + 1]["owner"] != owner:
                stops.setdefault(i, "rear")
                return stops
    return stops


class LaneStudy:
    def __init__(self, seed=42, *, plan=None, directory=None):
        plan = plan or example(True)
        if not plan.two_way or len(plan.arms) != 3:
            raise ValueError("Connect all three two-way roads before editing lanes")
        rules = Rules()
        for key in plan.closed:
            rules = rules.connect(key, 1, 0).connect(key, 2, 0)
        self.seed = seed
        self.hub = plan.hub
        self.requests = lane_flow.demand(seed)
        self.directory = directory
        self.session = None
        self.history = []
        self.before = None
        self.prior = None
        self.case = self.draft = Scenario(rules)
        self.frames = self.case.run(seed, self.hub)
        self.start("new")

    @property
    def dirty(self):
        return self.case != self.draft

    @property
    def frame(self):
        return self.frames[self.step]

    @property
    def complete(self):
        return self.step == len(self.frames) - 1

    @property
    def tick(self):
        return self.frame["tick"]

    @property
    def previous(self):
        return self.before[self.step] if self.before else None

    def start(self, action):
        self.running = False
        self.step = 0
        self.holds = guide_steps(self.frames, self.case)
        self.trace = RunTrace(
            self.seed, True, directory=self.directory, session_id=self.session
        )
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="lane_controls",
            action=action,
            hub=self.hub,
            demand=self.requests,
            layout=self.case.snapshot(),
            before=self.prior.snapshot() if self.prior else None,
            duration=first_flow.TICKS,
            steps=first_flow.STEPS,
            **self.payload(),
        )

    def payload(self):
        frame = self.frame
        summary = {
            **totals(frame),
            "requested": frame["requested"],
            "substep": frame["substep"],
            "blocked": int(frame["blocked"]),
            "late": int(self.case.late),
            "spilling": int(frame["spilling"]),
            "owner": frame["owner"],
            "closed": len(self.case.rules.disconnected()),
        }
        if self.previous:
            summary["before"] = self.previous
        vehicles = []
        for body in frame["vehicles"]:
            rear, front = pose(self.case.rules, self.hub, body)
            vehicles.append({**body, "rear_xy": rear, "front_xy": front})
            if body["slot"] == 3:
                summary.update(
                    probe_in=body["in_lane"],
                    probe_out=body["out_lane"],
                    probe_route=body["route"],
                )
        return {"lanes": summary, "sample": {**frame, "vehicles": vehicles}}

    def finish(self, reason):
        self.running = False
        self.trace.finish(reason, self.tick, **self.payload())

    def stage(self, **changes):
        if self.running:
            self.toggle()
        self.draft = replace(self.draft, **changes)

    def discard(self):
        self.draft = self.case

    def apply(self):
        if not self.dirty:
            return
        if self.draft.rules.errors():
            raise ValueError("Fix the highlighted lane connections first")
        self._change(self.draft, "apply")

    def _change(self, case, action):
        frames = case.run(self.seed, self.hub)
        self.finish("restart")
        if action == "apply":
            self.history.append(self.case)
        self.prior = self.case
        self.before = [totals(f) for f in self.frames]
        self.case = self.draft = case
        self.frames = frames
        self.start(action)

    def undo(self):
        if self.history and not self.dirty:
            self._change(self.history[-1], "undo")
            self.history.pop()

    def restart(self):
        self.discard()
        self.finish("restart")
        self.start("restart")

    def toggle(self):
        if self.dirty:
            return
        if self.complete:
            self.restart()
        self.running = not self.running
        self.trace.emit(
            "action",
            self.tick,
            control="resume" if self.running else "pause",
            **self.payload(),
        )

    def advance(self, count=None):
        if self.dirty or self.complete:
            return
        stop = len(self.frames) - 1
        if count is not None:
            stop = min(
                self.step + count,
                min((s for s in self.holds if s > self.step), default=stop),
            )
        while self.step < stop:
            self.step += 1
            self.trace.emit("lane_frame", self.tick, **self.payload())
        if self.complete:
            self.finish("complete")
        elif self.step in self.holds:
            self.running = False
            self.trace.emit(
                "auto_pause",
                self.tick,
                reason="lane_guide",
                guide=self.holds[self.step],
                **self.payload(),
            )
