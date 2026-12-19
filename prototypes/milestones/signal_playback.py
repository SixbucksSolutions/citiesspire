"""Review precomputed movement without changing demand or a committed turn."""

from run_trace import RunTrace
from scaling_corridor import HUB, STEPS, TICKS
from signal_study import CYCLE, HORIZON, SignalRun, Timing, totals


def find_vehicle(sample, junction, identity):
    return next(
        (v for v in sample["junctions"][junction]["vehicles"] if v["id"] == identity),
        None,
    )


def probe_steps(run, identity):
    handoff = next(
        i
        for i, f in enumerate(run.frames)
        if any(v["id"] == identity for v in f["link"])
    )
    arrival = next(
        i
        for i, f in enumerate(run.frames)
        if (v := find_vehicle(f, 1, identity)) and (v["reserved"] or v["speed"] == 0)
    )
    return handoff, arrival


def at_b(run, identity, step):
    return (
        sum(
            1
            for f in run.frames[1 : step + 1]
            if (v := find_vehicle(f, 1, identity)) and v["speed"] == 0
        )
        / STEPS
    )


class SignalPlayback:
    def __init__(self, seed=42, directory=None):
        self.base = SignalRun(seed)
        self.directory = directory
        self.session = None
        self.focus = 0
        self.group = [
            v
            for v in self.base.requests[0]
            if v["arrival"] == 0 and v["destination"] == "bridge"
        ]
        self.group.sort(key=lambda v: (v["origin"] != "us101", v["slot"]))
        self.handoff, self.arrival = probe_steps(self.base, self.group[0]["id"])
        # Place the lead car's observed arrival in B's last green tick,
        # leaving the earlier ticks available for any existing queue.
        self.align = Timing((self.arrival // STEPS - Timing().duration + 1) % CYCLE)
        self.start(self.base)

    @property
    def sample(self):
        return self.run.frames[self.step]

    @property
    def complete(self):
        return self.step == HORIZON

    @property
    def tick(self):
        return self.step // STEPS

    @property
    def dirty(self):
        return self.draft != self.run.timing

    @property
    def selected(self):
        return self.group[self.focus]

    def start(self, run):
        if run.seed != self.base.seed or run.requests != self.base.requests:
            raise ValueError("Cannot compare different traffic requests")
        if self.session:
            self.finish("restart")
        self.run = run
        self.focus = 0
        self.draft = run.timing
        self.preview = None
        self.running = False
        self.step = self.recorded = 0
        self.trace = RunTrace(run.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="signal_coordination",
            layout=run.timing.snapshot(),
            hub=HUB,
            steps_per_tick=STEPS,
            duration=TICKS,
            inputs={"junctions": run.nodes, "requests": run.requests},
            **self.payload(),
        )
        self.trace.emit("signal_frame", 0, sample=self.sample)

    def payload(self):
        def metrics(run):
            f = run.frames[self.step]
            b = f["junctions"][1]["approaches"]
            return {
                **totals(f),
                "link_wait": b["bridge"]["waiting"],
                "south_wait": b["i280"]["waiting"],
                "east_wait": b["us101"]["waiting"],
                "probe_wait": at_b(run, self.selected["id"], self.step),
            }

        s = {
            "substep": self.step % STEPS,
            "offset": self.run.timing.offset,
            "duration": self.run.timing.duration,
            "requested": self.sample["requested"],
            "probe": self.selected["slot"],
            "auto": metrics(self.base),
            "current": metrics(self.run),
        }
        return {"signals": s, "sample": self.sample}

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            self.trace.finish(reason, self.tick, **self.payload())

    def pause(self):
        if self.running:
            self.running = False
            self.trace.emit("action", self.tick, control="pause", **self.payload())

    def scrub(self, tick):
        self.pause()
        self.preview = tick % CYCLE

    def stage(self, timing):
        self.pause()
        self.draft = timing
        conflict = timing.conflict()
        self.preview = conflict[0] if conflict else timing.offset

    def discard(self):
        self.draft = self.run.timing
        self.preview = None

    def apply(self):
        if self.draft.conflict():
            raise ValueError("Resolve the signal conflict before applying")
        if self.dirty:
            run = (
                self.base
                if self.draft == self.base.timing
                else SignalRun(self.base.seed, self.draft)
            )
            self.start(run)
        self.preview = None

    def toggle(self):
        if self.dirty:
            return
        if self.running:
            self.pause()
            return
        if self.complete:
            self.start(self.run)
        self.preview = None
        self.running = True
        self.trace.emit("action", self.tick, control="resume", **self.payload())

    def seek(self, step, *, guided=False):
        if self.dirty:
            return
        self.preview = None
        step = min(HORIZON, max(0, step))
        if self.complete and step < HORIZON:
            self.start(self.run)
        holds = (self.handoff, self.arrival)
        if guided:
            step = min(step, next((h for h in holds if self.step < h), HORIZON))
        for i in range(self.recorded + 1, step + 1):
            self.trace.emit("signal_frame", i // STEPS, sample=self.run.frames[i])
        self.recorded = max(step, self.recorded)
        self.step = step
        if self.complete:
            self.finish("complete")
        elif not guided or step in holds:
            self.running = False
            self.trace.emit("action", self.tick, control="pause", **self.payload())
