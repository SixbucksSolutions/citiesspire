"""Replay the sf run. Playback diagnostics stay outside the committed turns."""

from loop_playback import Playback as LoopPlayback
from run_trace import RunTrace
from sf_telemetry import safe_fields


class Playback(LoopPlayback):
    def __init__(self, study, directory=None):
        self.index = 0
        self.fault = False
        super().__init__(study, directory)

    def select(self, index):
        if type(index) is not int or not 0 <= index <= 11:
            raise ValueError("Expected selection 0 through 11")
        self.index = index
        self.running = False
        self._checkpoint()

    def audit(self, fault):
        if type(fault) is not bool:
            raise ValueError("Expected a boolean audit mode")
        self.fault = fault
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
            self.trace.emit("sf_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def payload(self):
        return {
            "sf": safe_fields(
                {
                    **self.study.payload(self.step, self.index, self.fault),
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
            **self.payload()["sf"],
            "verified": 1,
            **safe_fields(result),
        }
        proof.finish("complete", self.step, sf=fields)
