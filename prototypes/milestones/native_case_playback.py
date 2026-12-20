"""Native committed frames with bounded navigation and case switching."""

from collections.abc import Callable

from loop_playback import Playback as LoopPlayback
from run_trace import RunTrace


class NativePlayback(LoopPlayback):
    namespace: str
    fields: Callable

    def payload(self):
        return {
            self.namespace: self.fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "running": self.running,
                    "speed": self.speed,
                    "complete": self.complete,
                }
            )
        }

    def _restart(self, selection=None):
        self._start_at(0, selection)

    def _start_at(self, at, selection):
        """Keep a comparison cutoff when switching recorded cases."""
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        if selection is not None:
            self.study.select(*selection)
        self.step = min(at, self.end)
        self.running = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in range(self.end + 1):
            self.trace.emit(self.study.event, step, sample=self.study.sample(step))
        self._checkpoint("complete" if self.complete else "pause")

    def verified(self, result):
        """Report bounded comparison evidence without closing the viewed run."""
        if (
            not isinstance(result, dict)
            or type(result.get("passed")) is not bool
            or any(
                type(result.get(key)) is not int
                or not 0 <= result[key] <= 1_000_000_000
                for key in ("matched", "total")
            )
            or result["matched"] > result["total"]
        ):
            raise ValueError("Expected bounded replay comparison counts")
        self.running = False
        proof = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        proof.emit("run_start", 0, **self.study.setup())
        proof.finish(
            "complete",
            self.step,
            **{
                self.namespace: {
                    **self.payload()[self.namespace],
                    "verified": 1,
                    **self.fields(result),
                }
            },
        )
