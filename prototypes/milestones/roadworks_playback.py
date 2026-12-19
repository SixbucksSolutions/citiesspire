"""Play immutable roadworks results, independent of process timing."""

from crossing_flow import STEPS, TICKS
from roadworks_study import CASES
from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.directory = directory
        self.session = None
        self.index = 0
        self.proof = None
        self.start("works")

    @property
    def identity(self):
        return self.study.order[self.index]

    @property
    def current(self):
        return self.arm.frames[self.tick]

    @property
    def complete(self):
        return self.tick == self.arm.end

    def start(self, case):
        if case not in CASES:
            raise ValueError("Unknown roadworks case")
        if self.session:
            self.finish("restart" if case == self.arm.case else "layout_change")
        self.arm = self.study.arms[case]
        self.tick = self.recorded = 0
        self.running = False
        self.trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.session
        )
        self.session = self.trace.session_id
        self.trace.emit("run_start", 0, **self.arm.setup, **self.payload())
        self.trace.emit("roadworks_frame", 0, sample=self.current)

    def payload(self):
        data = {
            "case": self.arm.case,
            "closed": int(self.current["closed"]),
            "capacity": self.study.capacity,
            "seed": self.study.seed,
            "slot": self.arm.by_id[self.identity]["slot"],
        }
        for name, arm in (("open", self.study.base), ("current", self.arm)):
            measures = dict(arm.at(self.tick)["counts"])
            if self.tick >= TICKS:
                measures["at_90"] = arm.stats["at_90"]
            if self.complete:
                measures = {**arm.stats, "probe_ticks": arm.travel.get(self.identity)}
            data[name] = measures
        if self.proof:
            for key in ("workers", "matched", "total"):
                data[key] = self.proof[key]
        return {"roadworks": data, "sample": self.current}

    def finish(self, reason):
        self.running = False
        if not self.trace.closed:
            self.trace.finish(reason, self.tick, **self.payload())

    def select(self, case):
        if case != self.arm.case:
            end, old = self.complete, self.tick
            self.start(case)
            if end or old:
                self.seek(self.arm.end if end else old)

    def follow(self, n):
        self.index = (self.index + n) % len(self.study.order)
        self.trace.emit("action", self.tick, control="focus", **self.payload())

    def find(self):
        # Jump to the transfer with the same UUID in either layout.
        step = self.arm.handoffs.get(self.identity)
        if step is not None:
            self.seek((step + STEPS - 1) // STEPS)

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
        target = max(0, min(tick, self.arm.end))
        if self.complete and target < self.tick:
            self.start(self.arm.case)
        if guided:
            hold = next((h for h in self.study.holds if h > self.tick), self.arm.end)
            target = min(target, hold)
        for k in range(self.recorded + 1, target + 1):
            self.trace.emit("roadworks_frame", k, sample=self.arm.frames[k])
        self.tick = target
        self.recorded = max(target, self.recorded)
        if self.complete:
            self.finish("complete")
        elif not guided or target in self.study.holds:
            self.running = False
            self.trace.emit("action", target, control="pause", **self.payload())

    def display(self, fraction):
        """Draw measured positions within a tick, never extrapolate a stopped car."""
        if self.complete or not self.running or fraction <= 0:
            return self.current
        n = min(STEPS - 1, int(fraction * STEPS))
        if n == 0:
            return self.current
        rows = self.arm.frames[self.tick + 1]["deck_samples"][n - 1]
        on_deck = {slot for slot, *_ in rows}
        vehicles = [
            v
            for v in self.current["vehicles"]
            if v["stage"] != "bridge" and v["slot"] not in on_deck
        ]
        vehicles.extend(
            {
                **self.arm.by_slot[slot],
                "stage": "bridge",
                "route": r,
                "lane": lane,
                "progress": progress,
                "stopped": stop,
            }
            for slot, r, lane, progress, stop in rows
        )
        return {**self.current, "vehicles": vehicles}

    def record_check(self, proof):
        self.proof = proof
        # A check can happen after the last turn file closed. Keep it
        # separate from the turn stream and attach to the same reader.
        trace = RunTrace(self.study.seed, True, self.directory, session_id=self.session)
        trace.emit("run_start", 0, scenario="roadworks_check")
        trace.finish(
            "complete",
            TICKS,
            roadworks={
                "case": "verification",
                "workers": proof["workers"],
                "total": proof["total"],
                "matched": proof["matched"],
            },
            proof=proof,
        )
