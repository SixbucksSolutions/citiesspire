"""Discrete playback of paired immutable turn-sequence trials."""

from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.directory = directory
        self.session = None
        self.movement = "return"
        self.start(study, False)

    @property
    def arm(self):
        return self.study.candidate if self.applied else self.study.base

    @property
    def slot(self):
        if self.movement == "return":
            return self.study.probe
        return self.study.probes[self.movement]

    @property
    def median_tick(self):
        return self.arm.outcomes[self.slot]["replan_tick"]

    @property
    def holds(self):
        if self.movement == "return":
            return self.study.holds
        return tuple(sorted({t for t in (self.median_tick, self.study.peak) if t}))

    def follow(self, movement):
        if movement not in self.study.movements:
            raise ValueError("Unknown movement")
        self.movement = movement
        self.trace.emit(
            "action", self.current["tick"], control="focus", **self.payload()
        )

    @property
    def end(self):
        return self.study.end

    @property
    def current(self):
        return self.arm.at(self.tick)

    @property
    def complete(self):
        return self.tick == self.end

    def sample(self, tick):
        return self.study.sample(self.applied, tick)

    def payload(self):
        data = {
            "side": self.study.side,
            "applied": int(self.applied),
            "bypass": int(self.study.bypass),
            "probe": self.slot,
        }
        for name, arm in (("base", self.study.base), ("current", self.arm)):
            measures = dict(arm.at(self.tick)["counts"])
            probe = arm.outcomes.get(self.slot, {})
            replan = probe.get("replan_tick")
            if replan is not None and replan <= self.tick:
                measures["probe_replan_tick"] = replan
            if self.tick >= arm.end:
                completed = [
                    v["travel"]
                    for v in arm.outcomes.values()
                    if v["status"] == "completed"
                ]
                measures["mean"] = (
                    sum(completed) / len(completed) if completed else None
                )
                measures["probe_ticks"] = probe.get("travel")
                measures["probe_path"] = probe.get("path", [])
            data[name] = measures
        return {"path": data, "sample": self.current}

    def start(self, study, applied: bool):
        if self.session:
            self.finish("restart")
        self.study = study
        self.applied = applied
        self.tick = self.recorded = 0
        self.running = False
        self.trace = RunTrace(study.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit("run_start", 0, **study.setup(applied), **self.payload())
        self.trace.emit("path_frame", 0, sample=self.sample(0))

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            # A shared comparison clock may outlive this arm's last real frame.
            self.trace.finish(reason, self.current["tick"], **self.payload())

    def record_check(self, matched: int | None):
        # Verification can run after the playback trace has closed.
        trace = RunTrace(self.study.seed, True, self.directory, session_id=self.session)
        trace.emit("run_start", 0, scenario="path_verification")
        trace.finish(
            "complete",
            self.end,
            path={
                "side": self.study.side,
                "bypass": int(self.study.bypass),
                "verified": int(matched is not None),
                "matched": matched,
                "total": self.study.base.end + self.study.candidate.end + 2,
            },
        )

    def toggle(self):
        if self.complete or self.trace.closed:
            self.start(self.study, self.applied)
        self.running = not self.running
        self.trace.emit(
            "action",
            self.current["tick"],
            control="resume" if self.running else "pause",
            **self.payload(),
        )

    def seek(self, tick, *, guided=False):
        target = max(0, min(tick, self.end))
        if self.trace.closed and target < self.tick:
            self.start(self.study, self.applied)
        if guided:
            hold = next((h for h in self.holds if h > self.tick), self.end)
            target = min(target, hold)
        for k in range(self.recorded + 1, min(target, self.arm.end) + 1):
            self.trace.emit("path_frame", k, sample=self.sample(k))
        self.recorded = max(self.recorded, min(target, self.arm.end))
        self.tick = target
        if self.complete:
            self.finish("complete")
        elif not guided or target in self.holds:
            self.running = False
            self.trace.emit(
                "action", self.current["tick"], control="pause", **self.payload()
            )
