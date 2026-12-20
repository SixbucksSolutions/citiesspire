"""The two Rust dispatch traces are diagnostics over one immutable traffic run."""

from busy_flow import TRANSFER
from native_case_playback import NativePlayback
from native_handoff_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_handoff"
    fields = staticmethod(safe_fields)

    def select(self, slot):
        self.study.select(slot)
        self.seek(self.step)

    def test_loss(self):
        self.study.fault = self.study.lost_claim()
        super().seek(TRANSFER)

    def seek(self, step):
        self.study.fault = None
        super().seek(step)

    def play(self):
        self.study.fault = None
        super().play()
