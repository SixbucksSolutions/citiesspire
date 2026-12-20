"""View an isolated path or inspect its permitted destination set."""

from coverage_telemetry import safe_fields
from native_case_playback import NativePlayback


class Playback(NativePlayback):
    namespace = "coverage"
    fields = staticmethod(safe_fields)
    matrix = False

    def payload(self):
        result = super().payload()
        result[self.namespace]["matrix"] = int(self.matrix)
        return result

    def select(self, index):
        self.study.select(index)
        self.seek(0)

    def inspect(self, *, fault=None, matrix=None):
        if any(v is not None and type(v) is not bool for v in (fault, matrix)):
            raise ValueError("Expected boolean display flags")
        if fault is not None:
            self.study.fault = fault
        if matrix is not None:
            self.matrix = matrix
        self.seek(self.step)
