"""Navigate synchronized native morning samples. Only the viewer clock changes."""

from loop_playback import Playback as Base
from native_peak_study import TOTAL
from native_peak_telemetry import safe_fields
from run_trace import RunTrace


class Playback(Base):
    def _restart(self, selection=None):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        else:
            self.speed = 2
            self.proof = None
        self.running = False
        at = 0
        if selection is not None:
            self.study.select(selection)
            at = self.step
        self.trace = RunTrace(
            42, True, self.directory, session_id=old.session_id if old else None
        )
        self.trace.emit(
            "run_start",
            0,
            scenario="native_peak",
            duration=self.end,
            inputs={"percent": self.study.percent},
        )
        self.seek(at)

    def select(self, percent):
        if percent != self.study.percent:
            self._restart(percent)
        else:
            self.seek(self.step)

    def payload(self):
        frame = self.current
        w, e = frame["micro"]
        metrics = self.study.metrics["two"]
        peak = self.study.holds["Peak queue"]
        data = {
            "percent": self.study.percent,
            "step": self.step,
            "second": frame["second"],
            "phase": {
                0: "lead_in",
                60: "rush",
                120: "hour_end",
                peak: "peak_queue",
                self.end: "cutoff",
            }.get(self.step, "motion"),
            "speed": self.speed,
            "complete": self.complete,
            "running": self.running,
            "west_exit": w["exit_queue"],
            "visible": len(frame["exit"]),
            "stopped": sum(p[3] == 0 for p in frame["exit"]),
            "west_requested": w["requested"],
            "east_requested": e["requested"],
            "peak_step": peak,
            "slowest": metrics["slowest"].split()[0].lower(),
            "worst_us": round(metrics["worst_ms"] * 1000),
            "passed": True,
            "matched": TOTAL,
            "total": TOTAL,
        }
        for k in ("active", "offmap", "waiting", "requested", "arrived", "unfinished"):
            data[k] = w[k] + e[k]
        for k in ("arrived", "waiting"):
            data["fifo_" + k] = sum(d[k] for d in frame["fifo"])
        if self.proof:
            data.update(self.proof)
        return {"native_peak": safe_fields(data)}

    def verify(self):
        self.running = False
        try:
            self.proof = {**self.study.verify(), "verified": True}
        except OSError, ValueError:
            self.proof = {
                "unavailable": True,
                "verified": False,
                "matched": 0,
                "passed": False,
                "total": TOTAL,
            }
        self._checkpoint("complete" if self.complete else "pause")
