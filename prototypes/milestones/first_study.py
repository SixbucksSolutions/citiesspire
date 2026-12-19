"""Paired first-road experiments. Edits start a new matched run at tick zero."""

import first_flow as flow
from first_network import Plan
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
    return {key: frame[key] for key in COUNTERS}


def guide_steps(frames, blocked):
    """Stop before the obstruction clears, then with a truck straddling the exit."""
    if not frames[0]["unfinished"]:
        return ()
    holds = (
        [(flow.RELEASE_TICK - 1) * flow.STEPS, (flow.OPEN_TICK - 1) * flow.STEPS]
        if blocked
        else []
    )
    for step, frame in enumerate(frames[1:], 1):
        if frame["locked"] > frames[step - 1]["locked"] and any(
            car["reserved"] and car["kind"] == "truck" for car in frame["vehicles"]
        ):
            holds.append(step)
            break
    return tuple(holds)


def study(seed, plan, blocked):
    return flow.simulate(seed, plan.lengths(), blocked=blocked)


class Experiment:
    """Run controls, per-step evidence and undo for a single map window."""

    def __init__(self, seed, directory=None):
        self.seed = seed
        self.directory = directory
        self.history = []
        self.session = None
        self.plan = Plan()
        self.blocked = True
        self.frames = study(seed, self.plan, self.blocked)
        self.baseline = None
        self.previous = None
        self.start("new")

    def start(self, action):
        self.step = 0
        self.running = False
        self.holds = guide_steps(self.frames, self.blocked)
        self.trace = RunTrace(self.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="first_road",
            action=action,
            plan=self.plan.snapshot(),
            previous_plan=self.previous,
            block_until=flow.RELEASE_TICK if self.blocked else None,
            open_tick=flow.OPEN_TICK if self.blocked else None,
            demand=flow.demand(self.seed),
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
        if frame["owner"] is not None:
            summary["owner"] = frame["owner"]
        if self.before:
            for key in ("completed", "unserved", "unfinished", "waiting"):
                summary["before_" + key] = self.before[key]
        vehicles = []
        for body in frame["vehicles"]:
            point = self.plan.point
            vehicles.append(
                {
                    **body,
                    "front_xy": point(body["origin"], body["front"]),
                    "rear_xy": point(body["origin"], body["rear"]),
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
