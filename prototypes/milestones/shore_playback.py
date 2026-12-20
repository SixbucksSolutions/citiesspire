"""Static report navigation diagnostics; no simulated turns."""

from run_trace import RunTrace
from shore_telemetry import ENUMS, safe_fields


class Playback:
    def __init__(self, directory=None):
        self.direction = "east"
        self.selection = "deck"
        self.fields = {}
        self.trace = RunTrace(42, True, directory)
        self.trace.emit("run_start", 0, scenario="shore_inventory")

    def payload(self):
        return {
            "shore": dict(
                self.fields, direction=self.direction, selection=self.selection
            )
        }

    def show(self, direction: str, selection: str, fields: dict):
        if type(direction) is not str or direction not in ENUMS["direction"]:
            raise ValueError("Unknown shore direction")
        if type(selection) is not str or selection not in ENUMS["selection"]:
            raise ValueError("Unknown shore selection")
        self.direction, self.selection = direction, selection
        self.fields = safe_fields(fields)
        self.trace.emit(
            "action",
            0,
            control="complete" if selection == "crossing" else "pause",
            **self.payload(),
        )

    def close(self):
        self.trace.finish("window_close", 0, **self.payload())
