"""Timeline navigation on previously compared Rust recordings."""

from native_case_playback import NativePlayback
from native_commute_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_commute"
    fields = staticmethod(safe_fields)

    def _restart(self, selection=None):
        self.disk = {}
        super()._restart(selection)

    def switch(self, mode):
        # All four paths have already matched. Keep a single viewer recording
        # and cursor so changing the inspected source cannot advance traffic.
        self.study.select(mode)
        self.seek(self.step)

    def focus(self, slot):
        if type(slot) is not int or slot not in (0, 101):
            raise ValueError("Expected car 0 or truck 101")
        self.study.slot = slot
        self.seek(self.step)

    def payload(self):
        info = super().payload()
        info[self.namespace].update(self.disk)
        return info

    def verified(self, result):
        self.running = False
        self.disk = safe_fields({**result, "verified": result["passed"]})
        self._checkpoint("complete" if self.complete and result["passed"] else "pause")
