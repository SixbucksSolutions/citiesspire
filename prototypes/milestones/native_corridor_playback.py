"""Recorded gate variants share a clock, with independent replay evidence."""

from native_case_playback import NativePlayback
from native_corridor_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_corridor"
    fields = staticmethod(safe_fields)

    def focus(self, slot):
        if type(slot) is not int or slot not in (0, 101):
            raise ValueError("Expected the focus car or truck")
        self.study.slot = slot
        self.seek(self.step)

    def gate(self, mode):
        if mode not in ("open", "held"):
            raise ValueError("Unknown gate")
        if self.study.mode != mode:
            self._start_at(self.step, (mode,))
        else:
            self.seek(self.step)
