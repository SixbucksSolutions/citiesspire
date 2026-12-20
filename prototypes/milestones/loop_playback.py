"""Immutable queued-merge recording with bounded playback navigation."""

from loop_telemetry import safe_fields
from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.directory = directory
        self.speed = 1
        self._restart()

    @property
    def end(self):
        return self.study.end

    @property
    def complete(self):
        return self.step == self.end

    @property
    def current(self):
        return self.study.sample(self.step)

    def payload(self):
        return {
            "loop": safe_fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "running": self.running,
                    "speed": self.speed,
                    "complete": self.complete,
                }
            )
        }

    def _checkpoint(self, control="pause"):
        self.trace.emit("action", self.step, control=control, **self.payload())

    def _restart(self):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        self.step = 0
        self.running = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in range(self.end + 1):
            self.trace.emit("loop_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def play(self):
        if self.complete:
            self._restart()
        self.running = not self.running
        self._checkpoint("resume" if self.running else "pause")

    def seek(self, step):
        if type(step) is not int:
            raise ValueError("Expected an integer step")
        self.step = max(0, min(step, self.end))
        self.running = False
        self._checkpoint("complete" if self.complete else "pause")

    def advance(self):
        if not self.running:
            return
        if type(self.speed) is not int or self.speed not in (1, 2, 4):
            raise ValueError("Expected playback speed 1, 2 or 4")
        holds = sorted({*self.study.holds.values(), self.end})
        hold = next((h for h in holds if h > self.step), self.end)
        self.step = min(self.step + self.speed, hold)
        if self.step == hold:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    def close(self):
        self.running = False
        self.trace.finish("window_close", self.step, **self.payload())
