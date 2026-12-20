"""Select measured worker counts. The chart never drives a traffic tick."""

import subprocess

from loop_playback import Playback as Base
from native_scaling_study import LOADS, ROWS, best, check, first_dip, series, validate
from native_scaling_telemetry import safe_fields
from run_trace import RunTrace


class Study:
    def __init__(self, report, exe, directory=None):
        self.report = validate(report)
        self.exe = exe
        self.directory = directory
        self.end = len(report["workers"])
        self.select(LOADS[-1])

    def select(self, size):
        if size not in LOADS:
            raise ValueError("Unknown scaling load")
        self.size = size
        self.rows = series(self.report, size)
        self.traffic = self.report["traffic"][str(size)]
        self.fastest = best(self.rows)["workers"]
        dip = first_dip(self.rows)
        self.dip = dip["workers"] if dip else 0
        self.holds = {
            "one": 1,
            "two": min(2, self.end),
            "fastest": self.fastest,
            "limit": self.end,
        }
        if self.dip:
            self.holds["first_dip"] = self.dip

    def verify(self, count, inject):
        proof = check(
            self.exe, self.size, count, inject=inject, directory=self.directory
        )
        if proof["passed"] and proof["traffic"] != self.traffic:
            raise ValueError("Measured traffic differs from this build")
        return proof


class Playback(Base):
    def _restart(self, size=None):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        if size is not None:
            self.study.select(size)
        self.step = 1
        self.running = False
        self.proof = None
        self.trace = RunTrace(
            42, True, self.directory, session_id=old.session_id if old else None
        )
        self.trace.emit(
            "run_start",
            0,
            scenario="native_scaling",
            duration=self.end,
            inputs={"links": self.study.size},
        )
        self._checkpoint("complete" if self.complete else "pause")

    @property
    def current(self):
        return self.study.rows[self.step - 1]

    def payload(self):
        s = self.study
        row = self.current
        phase = next((k for k, n in s.holds.items() if n == self.step), "sample")
        d = {
            "step": self.step,
            "workers": self.step,
            "links": s.size,
            "running": self.running,
            "complete": self.complete,
            "speed": self.speed,
            "phase": phase,
            "fastest": s.fastest,
            "dip": s.dip,
            "peak": s.traffic["peak_active"],
            "finished": s.traffic["completed"],
            "unfinished": s.traffic["requested"] - s.traffic["completed"],
            "transfers": row["transfers"],
            "changing": row["changing"],
            "matched": row["matched"],
            "total": ROWS,
            "passed": True,
            "speedup_milli": round(1000 * row["speedup"]),
            "rate": round(row["rate"]),
            "worst_us": round(1000 * row["worst_ms"]),
        }
        if row["peak_mib"] is not None:
            d["peak_kib"] = round(row["peak_mib"] * 1024)
        if self.proof is not None:
            v = self.proof
            d.update(
                verified=v["passed"],
                injected=v["injected"],
                matched=v["matched"],
                passed=v["passed"],
            )
            if v.get("unavailable"):
                d.update(phase="error", unavailable=True)
            elif v["first"]:
                d.update(
                    phase="difference",
                    detected=v.get("expected_fault", False),
                    first=v["first"]["tick"],
                )
        return {"native_scaling": safe_fields(d)}

    def select(self, size):
        if size != self.study.size:
            self._restart(size)
        else:
            self.seek(1)

    def seek(self, step):
        if type(step) is not int:
            raise ValueError("Expected an integer worker count")
        self.step = min(self.end, max(1, step))
        self.proof = None
        self.running = False
        self._checkpoint("complete" if self.complete else "pause")

    def play(self):
        if self.end == 1:
            self.seek(1)
            return
        self.proof = None
        super().play()

    def advance(self):
        if not self.running:
            return
        self.step += 1
        if self.step in self.study.holds.values():
            self.seek(self.step)

    def verify(self, inject=False):
        self.running = False
        try:
            self.proof = self.study.verify(self.step, inject)
        except OSError, subprocess.SubprocessError, ValueError, RuntimeError:
            self.proof = {
                "passed": False,
                "matched": 0,
                "unavailable": True,
                "injected": inject,
            }
        self._checkpoint(
            "complete" if self.complete and self.proof["passed"] else "pause"
        )
