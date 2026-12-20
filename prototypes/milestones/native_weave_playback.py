"""Native committed frames with bounded navigation and case switching."""

from loop_playback import Playback as LoopPlayback
from native_weave_telemetry import safe_fields
from run_trace import RunTrace


class Playback(LoopPlayback):
    def payload(self):
        return {
            "native_weave": safe_fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "running": self.running,
                    "speed": self.speed,
                    "complete": self.complete,
                }
            )
        }

    def select(self, case):
        if type(case) is not str or case not in ("pass", "weave"):
            raise ValueError("Expected pass or weave case")
        self._restart(case)

    def _restart(self, case=None):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        if case is not None:
            self.study.select(case)
        self.step = 0
        self.running = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in range(self.end + 1):
            self.trace.emit(self.study.event, step, sample=self.study.sample(step))
        self._checkpoint()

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
            native_weave={
                **self.payload()["native_weave"],
                "verified": 1,
                **safe_fields(result),
            },
        )
