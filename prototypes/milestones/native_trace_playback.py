"""Navigate measured samples and the separate post-clock finish event."""

from loop_playback import Playback as Base
from native_trace_study import FAILED_AT, LAST, TOTAL
from native_trace_telemetry import safe_fields
from run_trace import RunTrace


class Playback(Base):
    def _restart(self, selection=None):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        else:
            self.speed = 2
        if selection is not None:
            self.study.select(selection)
        self.running = False
        # Replay and switching tabs do not repair changed evidence. Only an
        # explicit successful re-read can clear this session-wide error.
        if not old or not (self.proof and self.proof.get("unavailable")):
            self.proof = None
        self.trace = RunTrace(
            42, True, self.directory, session_id=old.session_id if old else None
        )
        self.trace.emit(
            "run_start",
            0,
            scenario="native_trace",
            duration=self.end,
            inputs={"mode": self.study.mode},
        )
        self.seek(FAILED_AT if selection == "failed" else 0)

    def select(self, mode):
        if mode != self.study.mode:
            self._restart(mode)
        else:
            self.seek(FAILED_AT if mode == "failed" else 0)

    def payload(self):
        s = self.study
        r = s.run
        *_, pending, charge, written, failed, active, completed = self.current
        fault = s.mode == "failed"
        if self.complete:
            written = r["written"]
            failed = fault
        if self.complete:
            pending = charge = 0
        phase = next((k for k, t in s.holds.items() if self.step == t), "motion")
        movement = min(self.step, LAST)
        payload = {
            "mode": s.mode,
            "step": self.step,
            "movement": movement,
            "phase": phase,
            "speed": self.speed,
            "complete": self.complete,
            "running": self.running,
            "committed": movement + 1,
            "pending": pending,
            "buffer_kib": (charge + 1023) // 1024,
            "written": written,
            "unwritten": movement + 1 - written,
            "peak_lines": r["peak_lines"],
            "peak_kib": (r["peak_bytes"] + 1023) // 1024,
            "peak_step": s.peak,
            "workers": r["workers"],
            "completed": completed,
            "active": active,
            "fault": fault,
            "failure_seen": failed,
            "native_us": r["native_ns"] // 1000,
            "loop_us": r["loop_ns"] // 1000,
            "sync_loop_us": s.sync["loop_ns"] // 1000,
            "total_us": r["total_ns"] // 1000,
            "flush_us": r["flush_ns"] // 1000,
            "drain_us": r["drain_ns"] // 1000,
            "matched": r["written"],
            "total": TOTAL,
            "passed": r["complete"],
            "recorded": self.complete and r["complete"],
        }
        if self.proof:
            payload.update(self.proof)
            if self.proof.get("unavailable"):
                payload["recorded"] = False
        return {"native_trace": safe_fields(payload)}

    def verify(self):
        self.running = False
        try:
            result = self.study.verify()
            self.proof = {**result, "verified": result["passed"]}
        except OSError, ValueError:
            self.proof = {
                "unavailable": True,
                "verified": False,
                "prefix_verified": False,
                "matched": 0,
                "passed": False,
            }
        self._checkpoint("complete" if self.complete else "pause")
