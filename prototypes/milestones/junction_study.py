"""Matched guidance runs and a common playback clock for the junction demo."""

from dataclasses import dataclass

import junction as j
from run_trace import RunTrace


@dataclass(frozen=True)
class Pair:
    early: dict
    late: dict

    def summary(self):
        result = {
            "substep": self.early["substep"],
            "blocked": int(self.early["blocked"]),
        }
        for prefix, frame in (("early", self.early), ("late", self.late)):
            for key in ("waiting", "queued", "missed", "completed", "unfinished"):
                result[f"{prefix}_{key}"] = frame[key]
            target = next(
                (
                    car
                    for car in frame["vehicles"]
                    if car["slot"] == frame["target_slot"]
                ),
                None,
            )
            if target:
                result[f"{prefix}_x"] = target["x"]
                result[f"{prefix}_y"] = target["y"]
        return result


def comparison(seed, blocked):
    early = j.simulate(seed, early=True, blocked=blocked)
    late = j.simulate(seed, early=False, blocked=blocked)
    if early[0]["vehicles"] != late[0]["vehicles"]:
        raise ValueError("Junction demand differs")
    return [Pair(a, b) for a, b in zip(early, late, strict=True)]


class Playback:
    """Forward playback only. Skipping ahead still logs all intermediate motion."""

    def __init__(self, seed, blocked, session_id=None, directory=None):
        self.frames = comparison(seed, blocked)
        self.blocked = blocked
        self.step = 0
        self.running = False
        miss = next(i for i, pair in enumerate(self.frames) if pair.late["missed"])
        turn = next(
            i
            for i, pair in enumerate(self.frames)
            if "target_cross" in pair.early["events"]
        )
        self.holds = (miss + j.STEPS // 2, turn + 6 * j.STEPS)
        self.trace = RunTrace(seed, True, session_id=session_id, directory=directory)
        self.trace.emit(
            "run_start",
            0,
            scenario="junction",
            demand=j.schedule(seed),
            guidance_ticks=[j.EARLY_GUIDANCE, j.LATE_GUIDANCE],
            release_tick=j.RELEASE_TICK if blocked else None,
            steps=j.STEPS,
            duration=j.TICKS,
            **self.payload(),
        )

    @property
    def pair(self):
        return self.frames[self.step]

    @property
    def tick(self):
        return self.step // j.STEPS

    @property
    def complete(self):
        return self.step == len(self.frames) - 1

    def payload(self):
        return {
            "junction": {"initial_blockage": int(self.blocked), **self.pair.summary()},
            "early": self.pair.early,
            "late": self.pair.late,
        }

    def toggle(self):
        if self.complete:
            return
        self.running = not self.running
        self.trace.emit(
            "action",
            self.tick,
            control="resume" if self.running else "pause",
            **self.payload(),
        )

    def finish(self, reason):
        self.running = False
        self.trace.finish(reason, self.tick, **self.payload())

    def advance(self, steps=None):
        """Advance by movement steps, stopping at the next guide unless finishing."""
        if self.complete:
            return
        end = len(self.frames) - 1
        if steps is None:
            stop = end
        else:
            upcoming = next((s for s in self.holds if s > self.step), end)
            stop = min(self.step + steps, upcoming, end)
        while self.step < stop:
            self.step += 1
            self.trace.emit("junction_frame", self.tick, **self.payload())
        if self.complete:
            self.finish("complete")
        elif self.step in self.holds:
            self.running = False
            self.trace.emit(
                "auto_pause", self.tick, reason="junction_guide", **self.payload()
            )
