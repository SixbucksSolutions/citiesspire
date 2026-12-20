"""Inspect actual trips without changing generation or replay."""

from native_case_playback import NativePlayback
from native_demand_telemetry import safe_fields


class Playback(NativePlayback):
    namespace = "native_demand"
    fields = staticmethod(safe_fields)

    def __init__(self, study, directory=None):
        self.side = "west"
        self.kind = "car"
        super().__init__(study, directory)

    def select(self, choice):
        if choice in ("west", "east"):
            self.side = choice
        elif choice in ("car", "truck"):
            self.kind = choice
        else:
            raise ValueError("Unknown trip filter")
        self.seek(self.step)

    def payload(self):
        data = super().payload()
        data[self.namespace].update(side=self.side, kind=self.kind)
        return data
