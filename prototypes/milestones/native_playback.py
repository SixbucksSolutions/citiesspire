"""Report navigation with an unchanged, complete reference recording."""

from native_telemetry import ENUMS, safe_fields
from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.step = 0
        self.running = False
        self.backend = "python"
        self.proof = "inspect"
        self.fields = {}
        reference = study.reference
        self.trace = RunTrace(study.seed, True, directory)
        self.trace.emit("run_start", 0, **reference.setup())
        for step in range(reference.end + 1):
            self.trace.emit("choice_frame", step, sample=reference.sample(step))

    def payload(self):
        return {
            "native_lab": dict(
                self.fields, backend=self.backend, step=self.step, proof=self.proof
            )
        }

    def show(self, backend: str, step: int, proof: str, payload: dict):
        if type(backend) is not str or backend not in ENUMS["backend"]:
            raise ValueError("Unknown native backend")
        if type(proof) is not str or proof not in ENUMS["proof"]:
            raise ValueError("Unknown native proof")
        if type(step) is not int or not 0 <= step <= self.study.reference.end:
            raise ValueError("Step outside reference recording")
        self.backend, self.step, self.proof = backend, step, proof
        self.fields = safe_fields(payload)
        self.trace.emit(
            "action",
            step,
            control="pause" if proof == "inspect" else "complete",
            **self.payload(),
        )

    def close(self):
        self.trace.finish("window_close", self.step, **self.payload())
