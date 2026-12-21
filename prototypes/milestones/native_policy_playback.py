"""Show the same movement in both recordings. Display controls never rerun motion."""

from loop_playback import Playback as Base
from native_policy_study import PAIRS
from native_policy_telemetry import PHASES, safe_fields
from run_trace import RunTrace


class Playback(Base):
    def _restart(self):
        old = getattr(self, "trace", None)
        if old:
            old.finish("restart", self.step, **self.payload())
        else:
            self.proof = None
            self.speed = 2
        self.running = False
        self.panel = "One driver"
        self.trace = RunTrace(
            42, True, self.directory, session_id=old.session_id if old else None
        )
        self.step = self.study.holds["Request"]
        self.trace.emit(
            "run_start",
            0,
            scenario="native_policy",
            duration=self.end,
            inputs={"model": "gateway-day-v1", "slot": self.study.slot},
        )
        if not old:
            self._checkpoint()

    @property
    def pair(self):
        left, right = PAIRS[self.panel]
        return self.study.cases[left], self.study.cases[right]

    @property
    def phase(self):
        return next(
            (
                PHASES[label]
                for label, k in reversed(self.study.holds.items())
                if k == self.step
            ),
            "motion",
        )

    def seek(self, step):
        if type(step) is not int:
            raise ValueError("Expected integer step")
        self.panel = "One driver"
        super().seek(max(self.study.holds["Request"], step))

    def compare(self, label):
        if label not in PAIRS:
            raise ValueError("Unknown comparison")
        self.running = False
        self.panel = label
        self._checkpoint("complete" if self.complete else "pause")

    def play(self):
        self.panel = "One driver"
        super().play()

    def advance(self):
        if not self.running:
            return
        if type(self.speed) is not int or self.speed not in (1, 2, 4):
            raise ValueError("Expected 1, 2 or 4")
        holds = self.study.holds
        target = min(i for i in holds.values() if i > self.step)
        if holds.get("Before", self.end) <= self.step < holds.get("Back in", self.end):
            # Keep the lateral motion legible at 36 steps per lane change.
            stride = 1 if self.changing else 2
        elif (
            holds.get("First exit", self.end)
            <= self.step
            < holds.get("Arrivals", self.end)
        ):
            stride = max(1, (target - self.step) // 32)
        elif self.step >= holds.get("Arrivals", self.end):
            stride = max(1, (target - self.step) // 12)
        else:
            stride = min(120, max(1, (target - self.step) // 8))
        self.step = min(target, self.step + self.speed * stride)
        if self.step == target:
            self.running = False
            self._checkpoint("complete" if self.complete else "pause")

    @property
    def changing(self):
        events = self.study.cases["toggle"].events
        return any(
            a[0] <= self.step < b[0]
            for a, b in zip(events[::2], events[1::2], strict=True)
        )

    def payload(self):
        base, case = self.pair
        diff = self.study.effects[self.panel]

        def lane(arm):
            pos = arm.poses.get(self.step)
            if pos:
                key = self.study.net["links"][pos[0]]["key"].split(".")
                if key[1] == "deck":
                    return int(key[2][1:])
            return 0

        data = {
            "step": self.step,
            "running": self.running,
            "speed": self.speed,
            "complete": self.complete,
            "phase": self.phase,
            "mode": case.mode,
            "slot": self.study.slot,
            "earlier": diff.earlier,
            "later": diff.later,
            "same": diff.same,
            "saved": diff.selected,
            "net": diff.net,
            "midnight": case.backlog,
            "base_midnight": base.backlog,
            "peak": case.peak,
            "base_peak": base.peak,
            "clearance": case.clearance,
            "base_clearance": base.clearance,
            "passes": case.pass_count,
            "brake_delta": case.starts - base.starts,
            "waiting_delta": case.waiting - base.waiting,
            "lane": lane(case),
            "base_lane": lane(base),
            "truck": case.truck[self.step][0] if self.step in case.truck else -1,
            "changing": self.changing if self.panel == "One driver" else False,
            "passed": True,
            "total": self.study.matched,
            "matched": self.study.matched,
        }
        if self.proof:
            data.update(self.proof)
        return {"native_policy": safe_fields(data)}

    def verify(self):
        self.running = False
        try:
            n = self.study.verify()
            self.proof = {"passed": True, "verified": True, "matched": n}
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            OverflowError,
            RecursionError,
        ):
            self.proof = {
                "passed": False,
                "verified": False,
                "unavailable": True,
                "matched": 0,
            }
        self._checkpoint("complete" if self.complete else "pause")
