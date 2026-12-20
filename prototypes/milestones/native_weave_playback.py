"""Select a validated passing or weaving experiment."""

from native_case_playback import NativePlayback
from native_weave_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_weave"
    fields = staticmethod(safe_fields)

    def select(self, case):
        if type(case) is not str or case not in ("pass", "weave"):
            raise ValueError("Expected pass or weave case")
        self._restart((case,))
