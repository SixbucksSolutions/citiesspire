"""Seek between sparse real snapshots without manufacturing intermediate turns."""

from native_case_playback import NativePlayback
from run_trace import RunTrace
from stream_telemetry import CASES, safe_fields


class Playback(NativePlayback):
    namespace = "stream"
    fields = staticmethod(safe_fields)

    def _restart(self, selection=None):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        if selection is not None:
            self.study.select(selection)
        self.step = 0
        self.running = False
        self.trace = RunTrace(
            self.study.seed,
            True,
            self.directory,
            session_id=old.session_id if old else None,
        )
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in self.study.holds.values():
            self.trace.emit("stream_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def select(self, mode):
        if type(mode) is not str or mode not in CASES:
            raise ValueError("Unknown stream mode")
        self._restart(mode)

    def seek(self, step):
        if type(step) is not int:
            raise ValueError("Expected integer step")
        stops = self.study.holds.values()
        if step > self.step:
            at = next((s for s in stops if s >= step), self.end)
        else:
            at = max((s for s in stops if s <= step), default=0)
        super().seek(at)

    def advance(self):
        if self.running:
            self.seek(self.step + 1)
