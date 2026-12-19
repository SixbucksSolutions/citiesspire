"""Report navigation kept separate from the complete deterministic study export."""

from day_study import SPLITS
from run_trace import RunTrace
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


def _events(study):
    yield (
        "run_start",
        0,
        {"scenario": "bay_workday", "inputs": study.inputs(), "layout": study.layout()},
    )
    for tick, sample in enumerate(study.frames()):
        payload = {"sample": sample}
        if tick == study.end:
            payload["summary"] = study.summary()
        yield "day_frame", tick, payload


def records(study):
    """Canonical committed bytes, identical to the live TurnStream projection."""
    stream = TurnStream()
    identity = {
        "schema": SCHEMA,
        "run_id": new_run_id(),
        "session_id": new_session_id(),
        "seed": study.seed,
        "demo": True,
    }
    for event, tick, payload in _events(study):
        row = stream.consume(dict(identity, event=event, tick=tick, **payload))
        if row is not None:
            yield json_bytes(row)


class Playback:
    def __init__(self, study, directory=None):
        self.directory = directory
        self.study = study
        self.tick = 0
        self.direction = "west"
        self.period = "am"
        self.west = self.east = 1
        self.trace = RunTrace(study.seed, True, directory)
        for event, tick, payload in _events(study):
            self.trace.emit(event, tick, **payload)
        # The report starts paused; recording the full model does not advance it.
        self._pause()

    def payload(self):
        lanes = self.west if self.direction == "west" else self.east
        result = self.study.cases[self.direction, lanes]
        frame = result.frames[self.tick]
        metrics = result.groups[self.period]
        baseline = self.study.cases[self.direction, 1].groups[self.period]
        return {
            "day": {
                "direction": self.direction,
                "period": self.period,
                "west": self.west,
                "east": self.east,
                "second": self.study.samples[self.tick],
                "completed": frame.completed,
                "outside": frame.outside,
                "upstream": frame.before,
                "downstream": frame.after,
                "on_road": frame.on_road,
                "count": metrics.count,
                "mean_minutes": metrics.mean,
                "travel_seconds": metrics.travel,
                "upstream_seconds": metrics.before,
                "downstream_seconds": metrics.after,
                "baseline_minutes": baseline.mean,
            }
        }

    def _pause(self, **extra):
        self.trace.emit("action", self.tick, control="pause", **self.payload(), **extra)

    def show(self, tick, west, east, direction, period):
        if (
            type(tick) is not int
            or not 0 <= tick <= self.study.end
            or type(west) is not int
            or type(east) is not int
            or (west, east) not in SPLITS
            or direction not in ("west", "east")
            or period not in ("am", "pm", "day")
        ):
            raise ValueError("Invalid report selection")
        self.tick, self.west, self.east = tick, west, east
        self.direction, self.period = direction, period
        self._pause()

    def checked(self, proof):
        check = {
            key: proof[key]
            for key in ("matched", "total", "passed")
            if type(proof.get(key)) in (int, bool)
        }
        trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        trace.emit("run_start", 0, scenario="bay_workday_verification")
        trace.finish("complete", self.tick, **self.payload(), check=check)

    def close(self):
        self.trace.finish("window_close", self.tick, **self.payload())
