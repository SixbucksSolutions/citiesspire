"""A matched crossing comparison with a separate deterministic trace per replay."""

from crossing_study import CASES, STEPS, TICKS
from run_trace import RunTrace


def _summary(arm, tick, identity, final):
    point = arm.trend[min(arm.end, tick)]
    summary = {
        **point,
        "entry_peak": max(s["entry"] for s in arm.trend[: min(tick, TICKS) + 1]),
        "after_peak": max(s["after"] for s in arm.trend[: min(tick, TICKS) + 1]),
    }
    if tick >= TICKS:
        summary["completed_at_90"] = arm.stats["completed"]
    if final:
        summary.update(
            paired=arm.stats["paired"],
            mean=arm.stats["matched_mean"],
            p95=arm.stats["matched_p95"],
            bay_trips=arm.stats["routes"]["bay"]["assigned"],
            gate_trips=arm.stats["routes"]["gate"]["assigned"],
            focus_time=arm.travel.get(identity, 0) / STEPS
            if identity in arm.travel
            else None,
        )
    return summary


class CrossingPlayback:
    def __init__(self, experiment, directory=None):
        self.experiment = experiment
        self.session = None
        self.directory = directory
        self.focus = 0
        self.start("base")

    @property
    def identity(self):
        return self.experiment.order[self.focus]

    @property
    def frame(self):
        return self.arm.result.frames[self.tick]

    @property
    def complete(self):
        return self.tick == self.arm.end

    def start(self, case):
        if case not in CASES:
            raise ValueError("Unknown crossing plan")
        if self.session:
            self.finish("restart" if self.arm.case == case else "layout_change")
        exp = self.experiment
        self.arm = exp.arms[case]
        self.tick = self.recorded = 0
        self.running = False
        self.trace = RunTrace(exp.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="regional_crossings",
            case=case,
            duration=self.arm.end,
            steps_per_tick=STEPS,
            demand=exp.requests,
            layout=self.arm.result.layout,
            inputs={"unserved": self.arm.result.unserved},
            **self.payload(),
        )
        self.trace.emit("crossing_frame", 0, sample=self.frame)

    def payload(self):
        crossing = {
            "case": self.arm.case,
            "requested": len(self.experiment.requests),
            "focus": self.arm.by_id[self.identity]["slot"],
            "checkpoint": TICKS,
        }
        for key, case in (("current", self.arm.case), ("base", "base")):
            crossing[key] = _summary(
                self.experiment.arms[case], self.tick, self.identity, self.complete
            )
        return {"crossings": crossing, "sample": self.frame}

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            self.trace.finish(reason, self.tick, **self.payload())

    def select(self, case):
        if self.arm.case == case:
            return
        t = self.tick
        final = self.complete
        self.start(case)
        if t:
            self.seek(self.arm.end if final else min(t, self.arm.end))

    def follow(self, direction):
        self.focus = (self.focus + direction) % len(self.experiment.order)
        self.trace.emit("action", self.tick, control="focus", **self.payload())

    def toggle(self):
        if self.complete:
            self.start(self.arm.case)
        self.running = not self.running
        self.trace.emit(
            "action",
            self.tick,
            control="resume" if self.running else "pause",
            **self.payload(),
        )

    def seek(self, tick, *, guided=False):
        tick = max(0, min(self.arm.end, tick))
        if self.complete and tick < self.tick:
            self.start(self.arm.case)
        holds = sorted({self.arm.peak("entry")["tick"], TICKS})
        if guided:
            tick = min(tick, next((t for t in holds if t > self.tick), self.arm.end))
        for i in range(self.recorded + 1, tick + 1):
            self.trace.emit("crossing_frame", i, sample=self.arm.result.frames[i])
        self.tick = tick
        self.recorded = max(tick, self.recorded)
        if self.complete:
            self.finish("complete")
        elif not guided or tick in holds:
            self.running = False
            self.trace.emit("action", tick, control="pause", **self.payload())

    def display(self, fraction):
        """Only interpolate a deck traversal between measured entry and exit steps."""
        if self.complete or not self.running or fraction <= 0:
            return self.frame
        return deck_frame(self.arm, self.tick, fraction)


def deck_frame(measurement, tick, fraction):
    """Animate only the known constant-speed deck leg of a recorded trip."""
    result = measurement.result
    frame = result.frames[tick]
    next_frame = result.frames[tick + 1]
    now = (tick + min(1, fraction)) * STEPS
    displayed = {v["id"]: v for v in frame["vehicles"]}
    for event in next_frame["events"]:
        if event["step"] > now:
            continue
        if event["event"] == "deck entered":
            identity = event["id"]
            displayed[identity] = {
                **measurement.by_id[identity],
                **event,
                "stage": "bridge",
                "progress": 0,
            }
        if event["event"] == "deck cleared":
            displayed.pop(event["id"], None)
    vehicles = []
    for v in displayed.values():
        if v["stage"] == "bridge":
            duration = result.layout["deck_time"][v["route"]] * STEPS
            start = v.get("step", tick * STEPS)
            v = {**v, "progress": min(1, v["progress"] + (now - start) / duration)}
        vehicles.append(v)
    return {**frame, "vehicles": vehicles}
