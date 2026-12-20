"""Replay the client run. Playback diagnostics stay outside the committed turns."""

from client_telemetry import safe_fields
from loop_playback import Playback as LoopPlayback
from run_trace import RunTrace


class Playback(LoopPlayback):
    def __init__(self, study, directory=None):
        self.camera = "overview"
        super().__init__(study, directory)

    def move_camera(self, camera):
        if type(camera) is not str or camera not in ("overview", "follow"):
            raise ValueError("Expected overview or follow camera")
        self.camera = camera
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
            self.trace.emit("client_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def payload(self):
        return {
            "client": safe_fields(
                {
                    **self.study.payload(self.step),
                    "step": self.step,
                    "camera": self.camera,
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
        detected = result.get("detected", False)
        if type(detected) is not bool:
            raise ValueError("Expected boolean detection result")
        extra = {"detected": detected}
        if detected:
            first = result.get("first")
            if (
                not isinstance(first, dict)
                or type(first.get("tick")) is not int
                or not 0 <= first["tick"] <= 1_000_000_000
            ):
                raise ValueError("Expected bounded fault tick")
            extra["fault_tick"] = first["tick"]
        self.running = False
        proof = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        proof.emit("run_start", 0, **self.study.setup())
        fields = {
            **self.payload()["client"],
            "verified": 1,
            **safe_fields(result),
            **safe_fields(extra),
        }
        proof.finish("complete", self.step, client=fields)
