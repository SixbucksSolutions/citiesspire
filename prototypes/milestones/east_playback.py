"""Display navigation independent of complete committed eastbound recording."""

from east_telemetry import CAMERAS, safe_fields
from run_trace import RunTrace


class Playback:
    def __init__(self, study, directory=None):
        self.study = study
        self.directory = directory
        self.slot = 0
        self.camera = "follow"
        self._restart()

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
        return self.study.at(self.step)

    def payload(self):
        poses = {v["slot"]: v for v in self.current["vehicles"]}
        requests = {v["slot"]: v for v in self.study.trial.requests}
        fields = {
            "slot": self.slot,
            "step": self.step,
            "traffic_tick": self.tick,
            "substep": self.step % self.study.steps,
            "complete": self.complete,
            "camera": self.camera,
            **self.current["counts"],
            **self.proof,
        }
        for slot, prefix in ((self.slot, ""), (1 - self.slot, "other_")):
            pose = poses.get(slot, {})
            fields[prefix + "id"] = requests[slot]["id"]
            exit_step = self.study.trial.outcomes[slot].get("exit_step")
            status = "queued"
            if self.step < requests[slot]["arrival"]:
                status = "pending"
            elif exit_step is not None and exit_step <= self.step:
                status = "completed"
            fields[prefix + "segment"] = pose.get("segment", status)
            for key in ("x", "y"):
                fields[prefix + key] = pose.get(key)
            fields[prefix + "held"] = sum(1 << lane for lane in pose.get("lanes", []))
            if not prefix:
                fields.update(
                    vehicle_speed=pose.get("speed"),
                    lane=pose.get("lane"),
                    target=pose.get("target"),
                )
        return {"east": safe_fields(fields)}

    def _checkpoint(self, control="pause"):
        self.trace.emit("action", self.step, control=control, **self.payload())

    def _restart(self):
        previous = getattr(self, "trace", None)
        session = previous.session_id if previous else None
        if previous:
            previous.finish("restart", self.step, **self.payload())
        self.step = 0
        self.running = False
        self.proof = {}
        self.trace = RunTrace(self.study.seed, True, self.directory, session_id=session)
        self.trace.emit("run_start", 0, **self.study.setup())
        for step in range(self.end + 1):
            self.trace.emit("east_frame", step, sample=self.study.sample(step))
        self._checkpoint()

    def toggle(self):
        if self.complete:
            self._restart()
        self.running = not self.running
        self._checkpoint("resume" if self.running else "pause")

    def seek(self, step, *, guided=False):
        if type(step) is not int:
            raise ValueError("Expected an integer step")
        target = max(0, min(step, self.end))
        holds = sorted(set(self.study.holds))
        if guided:
            target = min(target, next((h for h in holds if h > self.step), self.end))
        self.step = target
        if self.complete or not guided or target in holds:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    def follow(self, slot):
        if type(slot) is not int or slot not in (0, 1):
            raise ValueError("Expected car or truck slot")
        self.slot = slot
        self.look("follow")

    def look(self, camera):
        if type(camera) is not str or camera not in CAMERAS:
            raise ValueError("Unknown camera")
        self.camera = camera
        if not self.running:
            self._checkpoint("complete" if self.complete else "pause")

    def checked(self, proof):
        self.proof = safe_fields(
            {key: proof[key] for key in ("matched", "total", "passed") if key in proof}
        )
        trace = RunTrace(
            self.study.seed, True, self.directory, session_id=self.trace.session_id
        )
        trace.emit("run_start", 0, scenario="east_crossing_verification")
        trace.finish("complete", self.step, **self.payload(), check=self.proof)

    def close(self):
        self.running = False
        self.trace.finish("window_close", self.step, **self.payload())
