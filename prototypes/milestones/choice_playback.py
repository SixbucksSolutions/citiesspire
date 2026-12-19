"""Incremental recording and display navigation for the matched lane study."""

from choice_telemetry import safe_fields
from run_trace import RunTrace

MODES = ("required", "solo", "mixed", "all")
COUNTS = (
    "requested",
    "completed",
    "unfinished",
    "queued",
    "offmap",
    "peak",
    "braking",
    "required",
    "optional",
    "waiting",
)
EFFECTS = (
    "paired",
    "base_time",
    "current_time",
    "gainers",
    "losers",
    "focus_saved",
    "others_saved",
    "net_saved",
    "largest_loss",
    "loss_slot",
    "unfinished",
    "base_unfinished",
)


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.directory = directory
        self.mode = "solo"
        self.trace: RunTrace
        self._restart()

    @property
    def slot(self):
        return 0

    @property
    def end(self):
        return self.study.end

    @property
    def tick(self):
        return self.step // self.study.steps

    @property
    def complete(self):
        return self.step == self.end

    @property
    def current(self):
        return self.study.at(self.mode, self.step)

    def payload(self):
        focus = next((v for v in self.current["vehicles"] if v["slot"] == 0), {})
        return {
            "choice": safe_fields(
                {
                    "mode": self.mode,
                    "slot": 0,
                    "step": self.step,
                    "traffic_tick": self.tick,
                    "substep": self.step % self.study.steps,
                    "complete": int(self.complete),
                    **{key: self.current["counts"].get(key) for key in COUNTS},
                    **{key: focus.get(key) for key in ("x", "y", "lane", "target")},
                    **{
                        (
                            "final_unfinished" if key == "unfinished" else key
                        ): self.study.comparison(self.mode).get(key)
                        for key in EFFECTS
                    },
                    "vehicle_speed": focus.get("speed"),
                    "held": sum(1 << lane for lane in focus.get("lanes", [])),
                }
            )
        }

    def _checkpoint(self, control="pause"):
        self.trace.emit("action", self.step, control=control, **self.payload())

    def _record(self, target):
        for step in range(self.recorded + 1, target + 1):
            self.trace.emit("choice_frame", step, sample=self.study.sample(step))
        self.recorded = max(self.recorded, target)

    def _restart(self):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        self.step = 0
        self.running = False
        self.proof = {}
        self.recorded = -1
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        self._record(0)
        self._checkpoint()

    def select(self, mode):
        if type(mode) is not str or mode not in MODES:
            raise ValueError("Unknown lane policy")
        self.mode = mode
        self.running = False
        self._checkpoint("complete" if self.complete else "pause")

    def toggle(self):
        if self.complete:
            self._restart()
        self.running = not self.running
        self._checkpoint("resume" if self.running else "pause")

    def seek(self, step, *, guided=False):
        if type(step) is not int:
            raise ValueError("Expected an integer step")
        target = max(0, min(step, self.end))
        holds = sorted(
            {self.study.start, self.study.middle, self.study.finish, self.end}
        )
        if guided:
            target = min(target, next((h for h in holds if h > self.step), self.end))
        self._record(target)
        self.step = target
        if self.complete or not guided or target in holds:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    def checked(self, proof):
        self.proof = {
            key: proof[key]
            for key in ("matched", "total", "passed")
            if type(proof.get(key)) in (int, bool)
        }
        trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        trace.emit("run_start", 0, scenario="lane_choice_verification")
        payload = self.payload()
        payload["choice"].update(safe_fields(self.proof))
        trace.finish("complete", self.step, **payload, check=self.proof)

    def close(self):
        self.running = False
        self.trace.finish("window_close", self.step, **self.payload())
