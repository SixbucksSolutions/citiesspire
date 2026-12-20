"""Replay the split run. Worker diagnostics stay outside the committed turns."""

from handoff_telemetry import safe_fields
from loop_playback import Playback as LoopPlayback
from run_trace import RunTrace


class Playback(LoopPlayback):
    def payload(self):
        return {
            "handoff": safe_fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "running": self.running,
                    "speed": self.speed,
                    "complete": self.complete,
                }
            )
        }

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
        proof.emit("run_start", 0, **self.study.setup())
        fields = {
            **self.payload()["handoff"],
            "verified": 1,
            **safe_fields(result),
        }
        proof.finish("complete", self.step, handoff=fields)
