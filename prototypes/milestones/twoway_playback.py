"""Replay the twoway run. Playback diagnostics stay outside the committed turns."""

from loop_playback import Playback as LoopPlayback
from run_trace import RunTrace
from twoway_telemetry import safe_fields


class Playback(LoopPlayback):
    def __init__(self, study, directory=None):
        self.direction = "west"
        super().__init__(study, directory)

    def follow(self, direction):
        if type(direction) is not str or direction not in ("east", "west"):
            raise ValueError("Expected east or west focus")
        self.direction = direction
        self.running = False
        self._checkpoint()

    def _restart(self, study=None):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        if study is not None:
            self.study = study
        self.step = 0
        self.running = False
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in range(self.end + 1):
            self.trace.emit("twoway_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def payload(self):
        return {
            "twoway": safe_fields(
                {
                    **self.study.payload(self.step, self.direction),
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
            **self.payload()["twoway"],
            "verified": 1,
            **safe_fields(result),
        }
        proof.finish("complete", self.step, twoway=fields)
