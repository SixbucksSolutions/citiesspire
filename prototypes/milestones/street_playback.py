"""Record only committed street trials while navigating their discrete frames."""

from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.directory = directory
        self.session = None
        self.slot = study.probe
        self.start(study)

    @property
    def arm(self):
        return self.study.arm

    @property
    def end(self):
        return self.study.end

    @property
    def current(self):
        return self.arm.at(self.tick)

    @property
    def complete(self):
        return self.tick == self.end

    def payload(self):
        data = {
            "key": self.study.key,
            "bypass": int(self.study.bypass),
            "slot": self.slot,
            "removed": self.study.removed,
            "affected": self.study.affected,
        }
        for name, arm in (("base", self.study.base), ("current", self.arm)):
            measures = dict(arm.at(self.tick)["counts"])
            if self.tick >= arm.end:
                completed = [
                    v["travel"]
                    for v in arm.outcomes.values()
                    if v["status"] == "completed"
                ]
                measures["mean"] = (
                    sum(completed) / len(completed) if completed else None
                )
                measures["probe_ticks"] = arm.outcomes.get(self.slot, {}).get("travel")
            data[name] = measures
        return {"street": data}

    def start(self, study):
        if self.session:
            self.finish("restart")
        self.study = study
        if self.slot not in self.arm.outcomes:
            self.slot = study.probe
        self.tick = self.recorded = 0
        self.running = False
        self.trace = RunTrace(study.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit("run_start", 0, **study.setup(), **self.payload())
        self.trace.emit("street_frame", 0, sample=study.sample(0))

    def follow(self, slot: int):
        if type(slot) is not int or slot not in self.arm.outcomes:
            raise ValueError("Unknown vehicle slot")
        self.slot = slot
        self.trace.emit(
            "action", self.current["tick"], control="focus", **self.payload()
        )

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            self.trace.finish(reason, self.current["tick"], **self.payload())

    def record_check(self, matched: int | None):
        trace = RunTrace(self.study.seed, True, self.directory, session_id=self.session)
        trace.emit("run_start", 0, scenario="street_verification")
        trace.finish(
            "complete",
            self.arm.end,
            street={
                "key": self.study.key,
                "bypass": int(self.study.bypass),
                "verified": int(matched is not None),
                "matched": matched,
                "total": self.arm.end + 1,
            },
        )

    def toggle(self):
        if self.complete or self.trace.closed:
            self.start(self.study)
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
            self.start(self.study)
        if guided:
            hold = next((h for h in self.study.holds if h > self.tick), self.end)
            target = min(target, hold)
        for k in range(self.recorded + 1, min(target, self.arm.end) + 1):
            self.trace.emit("street_frame", k, sample=self.study.sample(k))
        self.recorded = max(self.recorded, min(target, self.arm.end))
        self.tick = target
        if self.complete:
            self.finish("complete")
        elif not guided or target in self.study.holds:
            self.running = False
            self.trace.emit(
                "action", self.current["tick"], control="pause", **self.payload()
            )
