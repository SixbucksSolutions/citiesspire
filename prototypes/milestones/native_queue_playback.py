"""Immutable native committed turns with shared bounded playback navigation."""

from loop_playback import Playback as LoopPlayback
from native_queue_telemetry import safe_fields
from run_trace import RunTrace


class Playback(LoopPlayback):
    def payload(self):
        return {
            "native_queue": safe_fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "running": self.running,
                    "speed": self.speed,
                    "complete": self.complete,
                }
            )
        }

    def _restart(self):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        self.step = 0
        self.running = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, scenario="peninsula")
        for row in self.study.records:
            self.trace.emit(
                "tick_snapshot", row["tick"], sample_substep=12, **row["state"]
            )
        self._checkpoint()

    def verified(self, result):
        """Publish a terminal verification run without closing the viewed run."""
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
        proof.emit("run_start", 0, scenario="peninsula")
        fields = {
            **self.payload()["native_queue"],
            "verified": 1,
            **safe_fields(result),
        }
        proof.finish("complete", self.step, native_queue=fields)
