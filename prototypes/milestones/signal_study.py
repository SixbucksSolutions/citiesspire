"""Two neighboring fixed-time signals on the connected junction experiment."""

from dataclasses import dataclass

from scaling_corridor import STEPS, TICKS, Corridor

CYCLE = 24
HORIZON = TICKS * STEPS
ARMS = (("us101", "i280", "bridge"), ("bridge", "i280", "us101"))
NAMES = (("West", "North", "East"), ("Link", "South", "East"))


@dataclass(frozen=True)
class Timing:
    """Offset delays B's whole cycle. Duration changes only its link phase."""

    offset: int = 0
    duration: int = 9

    def __post_init__(self):
        if type(self.offset) is not int or not 0 <= self.offset < CYCLE:
            raise ValueError("Offset must be a whole tick within the cycle")
        if type(self.duration) is not int or not 5 <= self.duration <= 12:
            raise ValueError("Choose between 5 and 12 ticks of link green")

    def greens(self, junction, tick):
        t = (tick - (self.offset if junction else 0)) % CYCLE
        windows = ((0, self.duration if junction else 9), (11, 17), (18, 23))
        return tuple(
            origin
            for origin, (first, end) in zip(ARMS[junction], windows, strict=True)
            if first <= t < end
        )

    def conflict(self):
        """Single conflict box. Every change needs at least one clear tick."""
        for j in (0, 1):
            for tick in range(CYCLE):
                if len(self.greens(j, tick)) > 1:
                    return tick, "Link and South have green together."
        for j in (0, 1):
            for tick in range(CYCLE):
                a, b = self.greens(j, tick - 1), self.greens(j, tick)
                if a and b and a != b:
                    return tick, "Leave a clear tick before South starts."
        return None

    def permits(self, junction, step, origin):
        return origin in self.greens(junction, step // STEPS)

    def snapshot(self):
        return {
            "offset": self.offset,
            "duration": self.duration,
            "cycle": CYCLE,
            "phases": [[self.greens(j, t) for t in range(CYCLE)] for j in (0, 1)],
        }


def approach_rows(sample):
    for j, arms in enumerate(ARMS):
        for i, arm in enumerate(arms):
            yield f"{'AB'[j]}  {NAMES[j][i]}", sample["junctions"][j]["approaches"][arm]


def totals(sample):
    """Stops and waits count both legs. Through trips count once at final exit."""
    rows = [row for _, row in approach_rows(sample)]
    return {
        "waiting": round(sum(row["waiting"] for row in rows) * STEPS) / STEPS,
        "stops": sum(row["stops"] for row in rows),
        "spillback": round(sum(row["spillback"] for row in rows) * STEPS) / STEPS,
        "completed": sample["completed"],
        "unfinished": sample["requested"] - sample["completed"],
        "queued": sum(r["queued"] for r in rows) + len(sample["link"]),
        "transfers": sample["transfers"],
    }


class SignalRun:
    """Capture immutable observations of an actual traffic run for scrubbing."""

    def __init__(self, seed, timing=Timing()):
        if error := timing.conflict():
            raise ValueError(error[1])
        self.seed = seed
        self.timing = timing
        pair = Corridor(seed, 0, signal=timing.permits, background_count=16)
        self.requests = pair.requests
        self.nodes = pair.nodes
        self.frames = []

        def observe(step, a, b, link):
            self.frames.append(
                {
                    "tick": step // STEPS,
                    "substep": step % STEPS,
                    "greens": [timing.greens(j, step // STEPS) for j in (0, 1)],
                    "junctions": [a, b],
                    "link": [{"id": v["id"], "kind": v["kind"]} for v in link],
                    "transfers": pair.transfers,
                    "requested": pair.requested,
                    "completed": pair.completed,
                }
            )

        observe(0, pair.frames[0], pair.frames[1], [])
        for _ in range(TICKS):
            pair.advance(observe=observe)
