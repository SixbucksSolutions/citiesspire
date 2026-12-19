"""A single window can rewind measured runs without advancing the simulation."""

from first_flow import STEPS
from run_trace import RunTrace


class Playback:
    def __init__(self, comparison, session=None, directory=None):
        self.comparison = comparison
        self.directory = directory
        self.session = session
        self.holds = comparison.holds()
        self.start()

    def start(self):
        self.step = self.recorded = 0
        self.focus = self.comparison.focus
        self.running = False
        c = self.comparison
        self.trace = RunTrace(c.seed, True, self.directory, session_id=self.session)
        self.session = self.trace.session_id
        self.trace.emit(
            "run_start",
            0,
            scenario="driving_rules",
            case=c.case,
            demand=c.demand,
            horizon=c.steps,
            steps_per_tick=STEPS,
            variants=[
                {
                    "label": run.label,
                    "settings": run.settings,
                    "full_run_ms": run.timing_ms,
                    "first_difference": run.mismatch,
                }
                for run in (c.left, c.right)
            ],
            **self.payload(),
        )

    @property
    def tick(self):
        return self.step // STEPS

    @property
    def complete(self):
        return self.step == self.comparison.steps

    def payload(self):
        c = self.comparison
        summary = {
            "case": c.case,
            "step": self.step,
            "focus": self.focus,
            "horizon": c.steps,
            "matched": int(c.left.mismatch is None and c.right.mismatch is None),
        }
        samples = {}
        for side, arm in (("left", c.left), ("right", c.right)):
            row = arm.frames[self.step]
            samples[side] = row
            summary[side] = {
                key: row[key]
                for key in (
                    "queued",
                    "peak",
                    "min_gap",
                    "stopped_slide",
                    "over_budget",
                    "missed",
                    "successful",
                    "waiting",
                    "blocked",
                    "owner",
                )
                if key in row
            }
        return {"driving": summary, **samples}

    def finish(self, reason):
        self.running = False
        self.trace.finish(reason, self.tick, **self.payload())

    def follow(self, slot):
        if any(v["slot"] == slot for v in self.comparison.demand):
            self.focus = slot
            self.trace.emit("action", self.tick, control="focus", **self.payload())

    def restart(self):
        self.finish("restart")
        self.start()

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

    def seek(self, step):
        """Record every crossed sample once, plus the exact cursor on each pause."""
        self.running = False
        if self.complete and step < self.step:
            self.restart()
        self._show(max(0, min(self.comparison.steps, step)))
        if not self.complete:
            self.trace.emit("action", self.tick, control="pause", **self.payload())

    def _show(self, step):
        for k in range(self.recorded + 1, step + 1):
            self.step = k
            # The demand manifest maps slot to UUID and kind for both arms.
            # Avoid repeating it and the whole checkpoint for every substep.
            pair = self.comparison
            rows = {}
            for key, arm in (("left", pair.left), ("right", pair.right)):
                f = arm.frames[k]
                rows[key] = {
                    **f,
                    "vehicles": [
                        {
                            name: value
                            for name, value in v.items()
                            if name not in ("id", "kind")
                        }
                        for v in f["vehicles"]
                    ],
                }
            self.trace.emit(
                "driving_frame",
                self.tick,
                driving={"case": pair.case, "step": k},
                **rows,
            )
        self.recorded = max(self.recorded, step)
        self.step = step
        if self.complete and not self.trace.closed:
            self.finish("complete")

    def advance(self, steps):
        if self.complete:
            return
        next_stop = min(
            (h for h in self.holds if h > self.step), default=self.comparison.steps
        )
        self._show(min(self.step + steps, next_stop))
        if self.step in self.holds and not self.complete:
            self.running = False
            self.trace.emit(
                "auto_pause", self.tick, reason="driving_guide", **self.payload()
            )
