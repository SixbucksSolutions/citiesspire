"""Navigation events only; the Rust executable owns input loading."""

from intake_telemetry import ENUMS, safe_fields
from run_trace import RunTrace


class Playback:
    def __init__(self, directory=None):
        self.case = "queue"
        self.proof = "inspect"
        self.fields = {}
        self.trace = RunTrace(42, True, directory)
        self.trace.emit("run_start", 0, scenario="native_inputs")

    def payload(self):
        return {"intake": dict(self.fields, case=self.case, proof=self.proof)}

    def show(self, case, proof, payload):
        if type(case) is not str or case not in ENUMS["case"]:
            raise ValueError("Unknown input case")
        if type(proof) is not str or proof not in ENUMS["proof"]:
            raise ValueError("Unknown input proof")
        self.case, self.proof = case, proof
        self.fields = safe_fields(payload)
        self.trace.emit(
            "action",
            0,
            control="complete" if proof in ("check", "bad") else "pause",
            **self.payload(),
        )

    def close(self):
        self.trace.finish("window_close", 0, **self.payload())
