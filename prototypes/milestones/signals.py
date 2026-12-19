"""Original simplified deterministic bridge-entry actuated signal.

Inspired by FHWA's Signal Timing on a Shoestring, local controller parameters:
https://ops.fhwa.dot.gov/Publications/signal_timing/04.htm
This tick-scale teaching model uses minimum green, demand extension, competing
maximum green and all-red clearance.
Stopped bodies anywhere on an approach count as queue calls. Presence is a
100-map-pixel stop-line detector. Unadmitted demand and future arrivals are
unknown. Both freeway lanes share a phase. Timing ranges are conditional on
current calls and recomputed every tick.
"""

from corridor import LENGTHS


class ActuatedSignal:
    """Sample frozen body tuples once per tick, before any vehicle movement."""

    def __init__(self, minimum=3, maximum=8, clearance=1):
        if not (1 <= minimum <= maximum and clearance >= 1):
            raise ValueError("require 1 <= minimum <= maximum and clearance >= 1")
        if any(type(n) is not int for n in (minimum, maximum, clearance)):
            raise ValueError("signal durations must be integer ticks")
        self.minimum, self.maximum, self.clearance = minimum, maximum, clearance
        self.green = None
        self.age = 0
        self.pending = None
        self.remaining = 0
        self.last_tick = 0

    def advance(self, tick, freeway, surface):
        if tick != self.last_tick + 1:
            raise ValueError("signal requires consecutive ticks starting at one")
        self.last_tick = tick
        lanes = {
            name: {"waiting": 0, "detected": False}
            for name in ("freeway_left", "freeway_right", "surface")
        }
        for road, bodies in (("freeway", freeway), ("surface", surface)):
            for body in bodies:
                name = (
                    "surface"
                    if road == "surface"
                    else ("freeway_left" if body.lane == 0 else "freeway_right")
                )
                lanes[name]["waiting"] += int(body.speed == 0)
                if body.front >= LENGTHS[road] - 100:
                    lanes[name]["detected"] = True
        scores = {
            "freeway": sum(lanes[n]["waiting"] for n in lanes if n != "surface"),
            "surface": lanes["surface"]["waiting"],
        }
        calls = {
            "freeway": scores["freeway"] > 0
            or lanes["freeway_left"]["detected"]
            or lanes["freeway_right"]["detected"],
            "surface": scores["surface"] > 0 or lanes["surface"]["detected"],
        }
        reason = "Holding green with no competing call"
        if self.pending is not None:
            reason = "All-red clearance"
            if self.remaining == 0:
                self.green, self.pending = self.pending, None
                self.age = 0
                reason = "Serving waiting approach after clearance"
        elif self.green is None:
            self.green = max(("freeway", "surface"), key=lambda r: scores[r])
            self.age = 0
            reason = "Initial green favors the longest queue, then the freeway"
        else:
            other = "surface" if self.green == "freeway" else "freeway"
            if calls[other] and self.age >= self.minimum:
                if not calls[self.green] or self.age >= self.maximum:
                    reason = (
                        "Maximum green reached with competing call"
                        if self.age >= self.maximum
                        else "Green gapped out with competing call"
                    )
                    self.green, self.pending = None, other
                    self.remaining = self.clearance
                else:
                    reason = "Detector call extends green within competing maximum"
            elif self.age < self.minimum:
                reason = "Serving minimum green"
        next_green: dict[str, list[int | None]]
        if self.green is None:
            assert self.pending is not None
            lower = upper = self.remaining
            next_green = {self.pending: [lower, upper]}
            other = "surface" if self.pending == "freeway" else "freeway"
            next_green[other] = [lower + self.minimum + self.clearance, None]
            self.remaining -= 1
        else:
            other = "surface" if self.green == "freeway" else "freeway"
            lower = max(1, self.minimum - self.age)
            upper = max(1, self.maximum - self.age) if calls[other] else None
            next_green = {
                self.green: [0, 0],
                other: [
                    lower + self.clearance,
                    upper + self.clearance if upper is not None else None,
                ],
            }
            self.age += 1
        return {
            "tick": tick,
            "minimum_green": self.minimum,
            "green": self.green,
            "reason": reason,
            "lanes": lanes,
            "min_remaining": lower,
            "max_remaining": upper,
            "next_green": next_green,
        }
