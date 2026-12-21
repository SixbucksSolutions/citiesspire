"""Navigate two recorded trips in sequence. Arrow keys move a single substep."""

from loop_playback import Playback as Base
from native_trip_telemetry import PHASES, safe_fields
from run_trace import RunTrace


class Playback(Base):
    def _restart(self):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        else:
            self.speed = 2
            self.proof = None
        self.running = False
        self.trace = RunTrace(
            42, True, self.directory, session_id=old.session_id if old else None
        )
        self.trace.emit(
            "run_start",
            0,
            scenario="native_trip",
            duration=self.end,
            inputs={
                "model": "gateway-day-v1",
                "slots": [t.birth["slot"] for t in self.study.trips],
            },
        )
        self.step = 0
        # Base.play resumes an existing trip immediately. A second pause
        # at zero here would describe a stop the player never saw.
        if not old:
            self._checkpoint()

    def advance(self):
        if not self.running:
            return
        if type(self.speed) is not int or self.speed not in (1, 2, 4):
            raise ValueError("Expected playback speed 1, 2 or 4")
        # Skip frames on long stretches and slow down for each decision.
        hold = min(h for h in self.study.holds.values() if h > self.step)
        gap = hold - self.step
        stride = 1 if gap <= 10 else min(72, gap // 6)
        self.step = min(self.step + stride * self.speed, hold)
        if self.step == hold:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    def payload(self):
        trip, i = self.study.select(self.step)
        frame = trip.frames[i]
        before, after = frame["before"], frame["after"]
        reason = frame["reason"]
        n = self.study.report["steps"]
        data = {
            "step": self.step,
            "running": self.running,
            "complete": self.complete,
            "speed": self.speed,
            "side": trip.side,
            "kind": trip.birth["class"],
            "slot": frame["slot"],
            "index": i,
            "movement": frame["tick"],
            "phase": next(
                (PHASES[k] for k, j in reversed(trip.holds.items()) if j == i), "motion"
            ),
            "reason": reason,
            "before": before[3] if before else -1,
            "after": after[3] if after else -1,
            "leader": frame["leader_slot"] if frame["leader_slot"] is not None else -1,
            "room_mm": frame["limit_mm"] - before[2]
            if frame["limit_mm"] is not None
            else -1,
            "braked": trip.stats["brake_steps"],
            "stopped": trip.stats["stopped_steps"],
            "passed": True,
            "matched": n,
            "total": n,
        }
        if self.proof:
            data.update(self.proof)
        return {"native_trip": safe_fields(data)}

    def verify(self):
        self.running = False
        try:
            proof = self.study.verify()
            self.proof = {**proof, "verified": proof["passed"]}
        except OSError, ValueError:
            self.proof = {
                "unavailable": True,
                "verified": False,
                "matched": 0,
                "passed": False,
            }
        self._checkpoint("complete" if self.complete else "pause")
