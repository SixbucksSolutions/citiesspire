"""A fixed spatial split for the queued merge, with ordered, exclusive writers.

Workers share live bodies and the native lane index. Each phase runs downstream
first. A completed future is the barrier before the next batch can touch either.
The ownership table, unlike a drawing overlay, controls the next dispatch.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import groupby
from threading import get_ident

from choice_flow import Body

BOUNDARY = 100.0


@dataclass(frozen=True, slots=True)
class Receipt:
    """A movement executed by one owner and its disposition at commit."""

    identity: str
    executor: int
    owner: int | None
    x: float
    lanes: tuple[int, ...]

    @property
    def transferred(self):
        return self.owner is not None and self.executor != self.owner


def _apply(batch, action):
    visits = []
    for car in batch:
        action(car)
        visits.append(car.trip["slot"])
    return get_ident(), visits


class Team:
    """One dedicated thread per spatial region, in the same address space."""

    def __init__(self, workers):
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("Use one or two workers")
        self.workers = workers
        self.stack = ExitStack()
        self.pools = []
        self.threads: dict[int, int] = {}
        self.owners: dict[int, int] = {}
        self.frames: list[dict[int, Receipt]] = []
        self.departed: set[int] = set()
        self.identities: set[str] = set()

    def __enter__(self):
        if self.pools:
            raise RuntimeError("Use a fresh team per run")
        with ExitStack() as stack:
            for i in range(self.workers):
                self.pools.append(
                    stack.enter_context(
                        ThreadPoolExecutor(
                            max_workers=1, thread_name_prefix=f"region-{i}"
                        )
                    )
                )
            self.stack = stack.pop_all()
        return self

    def __exit__(self, *_):
        self.stack.close()

    def region(self, x):
        return int(self.workers == 2 and x >= BOUNDARY)

    def _admit(self, cars):
        previous = self.frames[-1] if self.frames else {}
        seen = set()
        for c in cars:
            slot = c.trip["slot"]
            identity = c.trip["id"]
            if slot in seen or slot in self.departed:
                raise ValueError("Duplicate or retired slot")
            seen.add(slot)
            if slot in self.owners:
                prior = previous[slot]
                if (
                    self.owners[slot] != prior.owner
                    or identity != prior.identity
                    or c.x != prior.x
                    or tuple(c.lanes) != prior.lanes
                ):
                    raise ValueError("Vehicle changed between worker steps")
            else:
                if identity in self.identities or c.x != 0:
                    raise ValueError("Unexpected admission or reused identity")
                self.identities.add(identity)
                self.owners[slot] = self.region(c.x)
        if seen != self.owners.keys():
            raise ValueError("Missing owned vehicle")

    def _phase(self, order, action):
        visits = {}
        for worker, group in groupby(
            order, key=lambda car: self.owners[car.trip["slot"]]
        ):
            # Wait before the next batch. Current-step reservations and movement
            # of the leader are immediately visible to the next follower.
            thread, slots = (
                self.pools[worker].submit(_apply, list(group), action).result()
            )
            if self.threads.setdefault(worker, thread) != thread or len(
                set(self.threads.values())
            ) != len(self.threads):
                raise RuntimeError("Partition lost its dedicated worker")
            for slot in slots:
                if slot in visits:
                    raise ValueError("Vehicle executed twice")
                visits[slot] = worker
        if visits != self.owners:
            raise ValueError("Missing or misrouted vehicle")
        return visits

    def step(self, step, cars: list[Body], decide, move):
        if step != len(self.frames):
            raise ValueError("Worker steps must be consecutive")
        self._admit(cars)
        order = sorted(cars, key=lambda c: (-c.x, c.trip["slot"]))
        self._phase(order, decide)
        moved = self._phase(order, move)
        live = {c.trip["slot"] for c in cars}
        if len(live) != len(cars) or not live.issubset(moved):
            raise ValueError("Unexpected body after movement")
        receipts = {}
        next_owners = {}
        for c in order:
            slot = c.trip["slot"]
            owner = None
            if slot in live:
                owner = self.region(c.x)
                next_owners[slot] = owner
            else:
                self.departed.add(slot)
            receipts[slot] = Receipt(
                c.trip["id"], moved[slot], owner, c.x, tuple(c.lanes)
            )
        # Commit all transfers together. A front landing on the boundary belongs
        # to the downstream worker, including when the rear is still upstream.
        self.owners = next_owners
        self.frames.append(receipts)
