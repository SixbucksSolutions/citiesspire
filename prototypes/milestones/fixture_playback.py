"""Diagnostic-only dashboard navigation; simulations belong to fixture runners."""

from fixture_telemetry import ENUMS, safe_fields
from run_trace import RunTrace


class Playback:
    def __init__(self, seed: int = 42, directory=None):
        self.case = "queue"
        self.proof = "inspect"
        self.fields = {}
        self.trace = RunTrace(seed, True, directory)
        self.trace.emit("run_start", 0, scenario="portable_fixtures")

    def payload(self):
        return {"fixtures": dict(self.fields, case=self.case, proof=self.proof)}

    def show(self, case: str, proof: str, payload: dict):
        if type(case) is not str or case not in ENUMS["case"]:
            raise ValueError("Unknown fixture case")
        if type(proof) is not str or proof not in ENUMS["proof"]:
            raise ValueError("Unknown fixture proof")
        self.case, self.proof = case, proof
        self.fields = safe_fields(payload)
        self.trace.emit(
            "action",
            0,
            control="pause" if proof == "inspect" else "complete",
            **self.payload(),
        )

    def close(self):
        self.trace.finish("window_close", 0, **self.payload())
