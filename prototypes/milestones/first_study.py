"""Paired first-road experiments. Edits start a new matched run at tick zero."""

import first_flow as flow
from first_network import SOUTH, Plan, example
from run_trace import RunTrace

COUNTERS = (
    "requested",
    "completed",
    "unfinished",
    "unserved",
    "cars",
    "trucks",
    "queued",
    "waiting",
    "locked",
)


def report(frame):
    result = {key: frame[key] for key in COUNTERS}
    if "groups" in frame:
        result.update(peak=frame["peak"], groups=frame["groups"])
    return result


def guide_steps(frames, blocked):
    """Stop for exit conditions, a reverse turn and a truck clearing the box."""
    if not frames[0]["unfinished"]:
        return ()
    holds = (
        [(flow.RELEASE_TICK - 1) * flow.STEPS, (flow.OPEN_TICK - 1) * flow.STEPS]
        if blocked
        else []
    )
    if "groups" in frames[0] and not blocked:
        # A southbound car is actually in the box at the stop.
        for step, frame in enumerate(frames):
            if any(
                v["reserved"] and v["direction"] == "south" and v["kind"] == "car"
                for v in frame["vehicles"]
            ):
                holds.append(step)
                break
    for step in range(holds[-1] + 1 if holds else 1, len(frames)):
        frame = frames[step]
        if frame["locked"] > frames[step - 1]["locked"] and any(
            car["reserved"] and car["kind"] == "truck" for car in frame["vehicles"]
        ):
            holds.append(step)
            break
    return tuple(holds)


def study(seed, plan, blocked):
    return flow.simulate(seed, plan.lengths(), blocked=blocked, two_way=plan.two_way)


class Experiment:
    """Run controls, per-step evidence and undo for a single map window."""

    def __init__(self, seed, directory=None, *, two_way=False):
        self.seed = seed
        self.directory = directory
        self.history = []
        self.session = None
        self.plan = example(True) if two_way else Plan()
        self.trips = flow.demand(seed, two_way=two_way)
        self.tracked = None
        self.blocked = not two_way
        self.frames = study(seed, self.plan, self.blocked)
        self.baseline = None
        self.previous = None
        self.start("new")

    def start(self, action):
        self.step = 0
        self.running = False
        self.holds = guide_steps(
            self.frames, self.blocked and any(k in self.plan.routes for k in SOUTH)
        )
        self.finished_at = {
            v["slot"]: i for i, f in enumerate(self.frames) for v in f["departures"]
        }
        self.trace = RunTrace(self.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="regional" if self.plan.two_way else "first_road",
            action=action,
            plan=self.plan.snapshot(),
            previous_plan=self.previous,
            block_until=flow.RELEASE_TICK if self.blocked else None,
            open_tick=flow.OPEN_TICK if self.blocked else None,
            demand=self.trips,
            lengths=self.plan.lengths(),
            steps=flow.STEPS,
            duration=flow.TICKS,
            **self.payload(),
        )

    @property
    def tick(self):
        return self.step // flow.STEPS

    @property
    def frame(self):
        return self.frames[self.step]

    @property
    def before(self):
        return self.baseline[self.step] if self.baseline else None

    @property
    def complete(self):
        return self.step == len(self.frames) - 1

    @property
    def tracked_body(self):
        return next(
            (v for v in self.frame["vehicles"] if v["slot"] == self.tracked), None
        )

    def follow(self, direction, kind):
        """Cycle within a cohort. Prefer a vehicle visible now on first selection."""
        group = [
            trip["slot"]
            for trip in self.trips
            if trip.get("direction") == direction and trip["kind"] == kind
        ]
        if not group:
            raise ValueError("No such vehicle group")
        if self.tracked in group:
            self.tracked = group[(group.index(self.tracked) + 1) % len(group)]
        else:
            active = {v["slot"] for v in self.frame["vehicles"]}
            self.tracked = next(
                (slot for slot in group if slot in active),
                next(
                    (
                        slot
                        for slot in group
                        if self.trips[slot]["route"] in self.plan.routes
                    ),
                    group[0],
                ),
            )
        self.trace.emit("action", self.tick, control="follow", **self.payload())

    def payload(self):
        frame = self.frame
        summary = {
            **report(frame),
            "substep": frame["substep"],
            "routes": len(self.plan.routes),
            "blocked": int(frame["blocked"]),
            "one_space": int(frame["one_space"]),
            "initial_blockage": int(self.blocked),
            "arms": len(self.plan.arms),
        }
        if self.plan.two_way:
            summary["tracked"] = self.tracked
            summary["allowed"] = sorted(self.plan.routes)
            if self.before:
                summary["before_groups"] = self.before["groups"]
                summary["before_peak"] = self.before["peak"]
        if frame["owner"] is not None:
            summary["owner"] = frame["owner"]
        if self.before:
            for key in ("completed", "unserved", "unfinished", "waiting"):
                summary["before_" + key] = self.before[key]
        vehicles = []
        for body in frame["vehicles"]:
            point = self.plan.point
            key = body.get("route", body["origin"])
            vehicles.append(
                {
                    **body,
                    "front_xy": point(key, body["front"]),
                    "rear_xy": point(key, body["rear"]),
                }
            )
        return {"first_road": summary, "sample": {**frame, "vehicles": vehicles}}

    def finish(self, reason):
        self.running = False
        self.trace.finish(reason, self.tick, **self.payload())

    def restart(self):
        self.finish("restart")
        self.start("restart")

    def edit(self, plan, action, *, blocked=None):
        if self.running:
            raise ValueError("Pause to edit the junction")
        if self.plan.two_way != plan.two_way:
            raise ValueError("Cannot change the demand set during a comparison")
        setting = self.blocked if blocked is None else blocked
        if (self.plan, self.blocked) == (plan, setting):
            return
        frames = study(self.seed, plan, setting)
        self.finish("restart")
        if action != "undo":
            self.history.append((self.plan, self.blocked))
        self.previous = {**self.plan.snapshot(), "initial_blockage": self.blocked}
        self.baseline = [report(frame) for frame in self.frames]
        self.frames = frames
        self.plan = plan
        self.blocked = setting
        self.start(action)

    def undo(self):
        if self.history and not self.running:
            plan, blocked = self.history[-1]
            self.edit(plan, "undo", blocked=blocked)
            self.history.pop()

    def toggle(self):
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
        if self.complete:
            return
        last = len(self.frames) - 1
        stop = (
            last
            if count is None
            else min(
                self.step + count, next((s for s in self.holds if s > self.step), last)
            )
        )
        while self.step < stop:
            self.step += 1
            self.trace.emit("road_frame", self.tick, **self.payload())
        if self.complete:
            self.finish("complete")
        elif self.step in self.holds:
            self.running = False
            self.trace.emit(
                "auto_pause", self.tick, reason="first_road_guide", **self.payload()
            )
