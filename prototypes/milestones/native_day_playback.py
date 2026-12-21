"""Replay measured snapshots without running or controlling the native clock."""

from loop_playback import Playback as Base
from native_day_study import MIDNIGHT, total
from native_day_telemetry import safe_fields
from run_trace import RunTrace

PHASES = {
    "Start": "start",
    "AM rush": "am",
    "Peak active": "peak",
    "PM rush": "pm",
    "18:00": "evening",
    "Midnight": "midnight",
    "+5 min": "drain",
    "Last exit": "last_exit",
    "Cutoff": "cutoff",
}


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
            scenario="native_day",
            duration=self.end,
            inputs={"model": "gateway-day-v1"},
        )
        self.seek(0)

    def payload(self):
        f = self.current
        r = self.study.report
        phase = next(
            (
                PHASES[k]
                for k, v in reversed(self.study.holds.items())
                if self.step == v
            ),
            "motion",
        )
        data = {
            "phase": phase,
            "step": self.step,
            "elapsed": f["elapsed"],
            "cars": f["cars"],
            "trucks": f["trucks"],
            "speed": self.speed,
            "complete": self.complete,
            "running": self.running,
            "peak_active": r["peak_active"],
            "peak_elapsed": r["peak_elapsed"],
            "midnight_backlog": total(r["midnight"], "unfinished"),
            "drain_steps": max(0, f["elapsed"] - MIDNIGHT),
            "west_active": f["counts"][0]["active"],
            "east_active": f["counts"][1]["active"],
            "cleared": self.complete and r["cleared"],
            "cutoff": r["cutoff"],
            "worst_us": round(self.study.metrics["two"]["worst_ms"] * 1000),
            "passed": r["passed"],
            "matched": r["receipt"]["matched"],
            "total": r["steps"],
        }
        for k in (
            "active",
            "offmap",
            "waiting",
            "requested",
            "arrived",
            "unfinished",
            "unserved",
        ):
            data[k] = total(f, k)
        if self.proof:
            data.update(self.proof)
        return {"native_day": safe_fields(data)}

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
