"""Python comparison for the finite lane-2 receiver on the accepted merge case."""

from copy import deepcopy

from east_flow import DECK_END, DECK_START
from east_study import Study
from fixture_format import FIXTURES
from fixture_lab import load

START, GATE, CAPACITY, STOP, RELEASE = DECK_END, 1355, 3, DECK_END - 1, 980


def occupants(rows):
    """Count body overlap using the committed public coordinates."""
    return {
        row["slot"]
        for row in rows
        if 2 in row["lanes"] and row["x"] >= START and row["x"] - row["length"] < GATE
    }


class Receiver:
    """Snapshot capacity before either ordered phase, including the release step."""

    def __init__(self, release):
        self.release = release
        self.step_number = 0
        self.full = False

    def step(self, step, cars, decide, move):
        self.step_number = step
        # Motion uses full precision. Public observations below use rounded poses.
        self.full = (
            sum(2 in c.lanes and c.x >= START and c.x - c.length < GATE for c in cars)
            >= CAPACITY
        )
        for car in sorted(cars, key=lambda c: (-c.x, c.trip["slot"])):
            decide(car)
        for car in sorted(cars, key=lambda c: (-c.x, c.trip["slot"])):
            move(car)

    def limit(self, car):
        if 2 not in car.lanes:
            return float("inf")
        if self.full and car.x < START:
            return STOP
        if self.step_number < self.release:
            return GATE
        return float("inf")


class SpillbackStudy(Study):
    def __init__(self, mode):
        if mode not in ("open", "held"):
            raise ValueError("Unknown receiver mode")
        self.release = 0 if mode == "open" else RELEASE
        receiver = Receiver(self.release)
        doc = load(FIXTURES / "merge.json", "merge")
        super().__init__(
            doc["seed"],
            requests=deepcopy(doc["body"]["inputs"]["requests"]),
            dispatcher=receiver,
            movement_limit=receiver.limit,
        )
        previous = set()
        self.receiver_samples = []
        for frame in self.trial.frames:
            rows = frame["vehicles"]
            current = occupants(rows)
            stopped = [r for r in rows if r["slot"] in current and r["stopped"]]
            leader = max(stopped, key=lambda r: (r["x"], -r["slot"]), default=None)
            self.receiver_samples.append(
                {
                    "open": frame["step"] >= self.release,
                    "used": len(current),
                    "free": CAPACITY - len(current),
                    "leader": None if leader is None else leader["slot"],
                    "deck_queue": sum(
                        2 in r["lanes"]
                        and r["stopped"]
                        and DECK_START <= r["x"] < START
                        for r in rows
                    ),
                    "entered": sorted(current - previous),
                    "cleared": sorted(previous - current),
                }
            )
            previous = current

    def setup(self):
        result = super().setup()
        result["inputs"]["receiver"] = {
            "lane": 2,
            "start": START,
            "gate": GATE,
            "capacity": CAPACITY,
            "release": self.release,
            "stop": STOP,
        }
        return result

    def sample(self, step):
        result = super().sample(step)
        result["receiver"] = deepcopy(self.receiver_samples[step])
        return result


def reference(mode):
    """Yield newline-terminated canonical committed records for one receiver mode."""
    yield from SpillbackStudy(mode).turns()
