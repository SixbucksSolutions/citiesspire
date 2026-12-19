"""Display navigation over a frozen, completely recorded diamond study."""

from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.directory = directory
        self.slot = 0
        self.pending = False
        self.trace: RunTrace
        self.select(False)

    @property
    def arm(self):
        return self.study.arm if self.applied else self.study.base

    @property
    def end(self):
        return self.study.end

    @property
    def complete(self):
        return self.tick == self.end

    @property
    def current(self):
        if self.pending:
            return self.study.arm.at(self.end)
        return self.arm.at(self.tick)

    def payload(self):
        shown = self.study.arm if self.pending else self.arm
        counts = self.current["counts"]
        focus = shown.outcomes.get(self.slot, {})
        planned = focus.get("planned")
        route = (
            "no_route"
            if planned == []
            else "detour"
            if focus.get("detour")
            else "direct"
            if planned
            else "unknown"
        )
        return {
            "diamond": {
                "applied": int(self.applied),
                "preview": int(self.pending),
                "slot": self.slot,
                "complete": int(self.complete),
                "counts_edited": int(self.pending or self.applied),
                "route": route,
                "stock_final_travel": self.study.base.outcomes.get(self.slot, {}).get(
                    "travel"
                ),
                "edit_final_travel": self.study.arm.outcomes.get(self.slot, {}).get(
                    "travel"
                ),
                **{
                    key: counts[key]
                    for key in (
                        "completed",
                        "unfinished",
                        "unserved",
                        "queued",
                        "offmap",
                        "detours",
                    )
                },
            }
        }

    def _checkpoint(self, control="pause"):
        self.trace.emit("action", self.tick, control=control, **self.payload())

    def select(self, applied: bool):
        if type(applied) is not bool:
            raise ValueError("Expected a design selection")
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.tick, **self.payload())
        self.applied = applied
        self.tick = 0
        self.running = self.pending = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for tick in range(self.end + 1):
            self.trace.emit("diamond_frame", tick, sample=self.study.sample(tick))
        self._checkpoint()

    def toggle(self):
        if self.complete:
            self.select(self.applied)
        self.pending = False
        self.running = not self.running
        self._checkpoint("resume" if self.running else "pause")

    def seek(self, tick, *, guided=False):
        if type(tick) is not int:
            raise ValueError("Expected an integer tick")
        target = max(0, min(tick, self.end))
        holds = sorted({self.study.fork, self.study.peak, self.end})
        if guided:
            target = min(target, next((h for h in holds if h > self.tick), self.end))
        self.tick = target
        if self.complete or not guided or target in holds:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    def follow(self, slot):
        if type(slot) is not int or slot not in self.arm.outcomes:
            raise ValueError("Unknown vehicle slot")
        self.slot = slot
        self._checkpoint("focus" if self.running else "pause")

    def preview(self, enabled: bool):
        if type(enabled) is not bool:
            raise ValueError("Expected a preview selection")
        self.running = False
        self.pending = enabled
        self._checkpoint()

    def checked(self, proof):
        trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        trace.emit("run_start", 0, scenario="diamond_verification")
        check = {
            key: proof[key]
            for key in ("matched", "total", "passed")
            if type(proof.get(key)) in (int, bool)
        }
        trace.finish("complete", self.tick, **self.payload(), check=check)

    def close(self):
        self.running = False
        self.trace.finish("window_close", self.tick, **self.payload())
