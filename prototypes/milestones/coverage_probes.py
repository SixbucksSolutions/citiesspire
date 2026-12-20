"""Isolated passenger probes over legal, oriented corridor sections."""

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from math import inf, isfinite

from choice_flow import Trial
from shore_probes import Polyline
from sim_identity import creation


class Probe(Polyline):
    """Observe real body overlap; graph adjacency alone never implies traversal."""

    def __init__(self, corridor, path: tuple[str, ...], slot: int, seed=42):
        if (
            not isinstance(path, tuple)
            or not path
            or not all(isinstance(k, str) for k in path)
            or not corridor.graph.legal(path)
        ):
            raise ValueError("Expected a legal nonempty oriented path")
        if type(slot) is not int or slot < 0:
            raise ValueError("Expected a nonnegative probe slot")
        try:
            self.sections = tuple(corridor.links[k] for k in path)
        except KeyError as exc:
            raise ValueError("Missing physical path section") from exc
        if any(
            len(s.points) < 2
            or any(not isfinite(v) for p in s.points for v in p)
            or any(a == b for a, b in pairwise(s.points))
            for s in self.sections
        ) or any(a.points[-1] != b.points[0] for a, b in pairwise(self.sections)):
            raise ValueError("Expected connected nondegenerate section geometry")
        self.points = self.sections[0].points + tuple(
            p for s in self.sections[1:] for p in s.points[1:]
        )
        self.measure()
        self.boundaries = [0.0]
        vertices = 0
        for section in self.sections:
            vertices += len(section.points) - 1
            self.boundaries.append(self.offsets[vertices])
        self.request = {
            **creation(seed, "vehicle", path, created_tick=0, world="coverage-probes"),
            "slot": slot,
            "path": list(path),
            "kind": "car",
            "route": "through",
            "arrival": 0,
            "lane": 1,
        }
        self.rows = []
        observations = []

        class Observer:
            def plan(self, body, step, events):
                return True

            def limit(self, body):
                return inf

            def entered(self, body, events):
                observations.append((body.x, body.length, body.speed))

        trial = Trial(
            seed,
            requests=[self.request],
            length=self.boundaries[-1],
            rear_exit=True,
            merge_ramp=False,
            routing=Observer(),
            decision=lambda body, _others, _step: (body.lane, "required", False),
        )
        self.end = trial.end
        if trial.outcomes[slot]["status"] != "completed":
            raise ValueError("Probe failed to clear destination")
        self._events: dict[int, list[dict]] = {}
        self._event(0, "depart")
        history = [path[0]]
        previous_front = previous_rear = -inf
        for step, (front, length, speed) in enumerate(observations):
            rear = front - length
            for index, seam in enumerate(self.boundaries[1:-1], 1):
                if previous_front < seam <= front:
                    history.append(path[index])
                    self._event(
                        step, "enter", source=path[index - 1], target=path[index]
                    )
                if previous_rear < seam <= rear:
                    self._event(
                        step, "release", source=path[index - 1], target=path[index]
                    )
            if step < self.end:
                current = min(len(path) - 1, bisect_right(self.boundaries, front) - 1)
                self.rows.append(
                    {
                        "id": self.request["id"],
                        "slot": slot,
                        "front": self.point(front),
                        "rear": self.point(rear),
                        "key": path[current],
                        "distance": front,
                        "speed": speed,
                        "held": [
                            s.id
                            for i, s in enumerate(self.sections)
                            if front >= self.boundaries[i]
                            and rear < self.boundaries[i + 1]
                        ],
                    }
                )
            previous_front, previous_rear = front, rear
        self._event(self.end, "complete")
        self.outcome = {
            "id": self.request["id"],
            "slot": slot,
            "path": history,
            "exit_step": self.end,
            "status": "completed",
        }

    def point(self, x):
        """Interpolate without the display rounding of the older shore probe."""
        i = max(0, min(len(self.points) - 2, bisect_right(self.offsets, x) - 1))
        t = (x - self.offsets[i]) / (self.offsets[i + 1] - self.offsets[i])
        return [
            a + t * (b - a)
            for a, b in zip(self.points[i], self.points[i + 1], strict=True)
        ]

    def _event(self, step, name, **fields):
        self._events.setdefault(step, []).append(
            {
                "event": name,
                "slot": self.request["slot"],
                "id": self.request["id"],
                **fields,
            }
        )

    def events(self, step):
        yield from (dict(event) for event in self._events.get(step, ()))


def drive(corridor, paths, seed=42, *, workers=1):
    """Return input order after isolated dispatch, reversing two-worker submission."""
    if type(workers) is not int or workers not in (1, 2):
        raise ValueError("Expected one or two workers")
    paths = tuple(paths)
    if workers == 1:
        return [Probe(corridor, path, slot, seed) for slot, path in enumerate(paths)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [
            pool.submit(Probe, corridor, paths[i], i, seed)
            for i in reversed(range(len(paths)))
        ]
        return [job.result() for job in reversed(jobs)]
