"""Record a trip experiment once per turn, independently of view controls."""

from demand_study import CASES, PURPOSES, TICKS
from run_trace import RunTrace


class DemandPlayback:
    def __init__(self, study, directory=None):
        self.study = study
        self.session = None
        self.directory = directory
        self.purpose = "commute"
        self.index = 0
        self.start("base")

    def start(self, case):
        if case not in CASES:
            raise ValueError("Unknown site layout")
        if self.session:
            self.finish("restart" if case == self.run.case else "layout_change")
        self.run = self.study.runs[case]
        self.tick = self.recorded = 0
        self.running = False
        self.trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.session
        )
        self.session = self.trace.session_id
        self.trace.emit("run_start", 0, **self.run.setup, **self.payload())
        self.trace.emit("demand_frame", 0, sample=self.frame)

    @property
    def frame(self):
        return self.run.snapshot(self.tick)

    @property
    def complete(self):
        return self.tick == self.run.end

    @property
    def identity(self):
        return self.run.groups[self.purpose][self.index]

    @property
    def trip(self):
        return self.run.by_id[self.identity]

    def payload(self):
        # A terminal comparison includes all requests on both sides even
        # when the baseline continues for several more ticks.
        base = self.study.base
        return {
            "trip_demand": {
                "case": self.run.case,
                "purpose": self.purpose,
                "slot": self.trip["slot"],
                "seed": self.run.seed,
                "checkpoint": TICKS,
                "base": base.snapshot(base.end if self.complete else self.tick)[
                    "by_purpose"
                ],
                "current": self.frame["by_purpose"],
            },
            "sample": self.frame,
        }

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            self.trace.finish(reason, self.tick, **self.payload())

    def select(self, case):
        if self.run.case == case:
            return
        tick, final = self.tick, self.complete
        self.start(case)
        if tick:
            self.seek(self.run.end if final else min(tick, self.run.end))

    def focus(self, purpose, change=0):
        if purpose not in PURPOSES:
            raise ValueError("Unknown trip purpose")
        self.index = ((self.index if purpose == self.purpose else 0) + change) % len(
            self.run.groups[purpose]
        )
        self.purpose = purpose
        self.trace.emit("action", self.tick, control="focus", **self.payload())

    def switcher(self):
        """Find an actual changed path, using the original IDs in both layouts."""
        other = self.run
        for group in dict.fromkeys((self.purpose, *PURPOSES)):
            for i, identity in enumerate(other.groups[group]):
                if other.measurement.routes.get(
                    identity
                ) != self.study.base.measurement.routes.get(identity):
                    self.purpose = group
                    self.index = i
                    self.trace.emit(
                        "action", self.tick, control="focus", **self.payload()
                    )
                    return True
        return False

    def toggle(self):
        if self.complete:
            self.start(self.run.case)
        self.running = not self.running
        self.trace.emit(
            "action",
            self.tick,
            control="resume" if self.running else "pause",
            **self.payload(),
        )

    def seek(self, tick, *, guided=False):
        tick = min(max(0, tick), self.run.end)
        if self.complete and tick < self.tick:
            self.start(self.run.case)
        if guided and self.tick < TICKS:
            tick = min(tick, TICKS)
        for i in range(self.recorded + 1, tick + 1):
            self.trace.emit("demand_frame", i, sample=self.run.snapshot(i))
        self.tick = tick
        self.recorded = max(self.recorded, tick)
        if self.complete:
            self.finish("complete")
        elif not guided or tick == TICKS:
            self.running = False
            self.trace.emit("action", tick, control="pause", **self.payload())

    def deck_tick(self):
        indices = [
            f["tick"]
            for f in self.run.result.frames
            if any(
                v["id"] == self.identity and v["stage"] == "bridge"
                for v in f["vehicles"]
            )
        ]
        return indices[len(indices) // 2] if indices else None
