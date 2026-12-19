"""Local process partitions for the connected-junction capacity experiment.

Each process owns whole corridors between ticks. There is no shared writable
world state. An independent, single-process run is the comparison reference.
"""

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from time import perf_counter_ns

from scaling_corridor import Corridor
from sim_identity import json_bytes

COUNTERS = (
    "active",
    "queued",
    "completed",
    "successful",
    "transfers",
    "requested",
    "link_queued",
)


@dataclass
class Batch:
    pid: int
    rows: list
    totals: tuple
    hot_index: int
    hot_ns: int
    compute_ns: int
    encode_ns: int


def _advance(corridors):
    """Publish committed states and all events. Time encoding on each worker."""
    compute = encode = 0
    hottest = (-1, -1)
    totals = [0] * len(COUNTERS)
    rows = []
    for corridor in corridors:
        t0 = perf_counter_ns()
        frame = corridor.advance()
        t1 = perf_counter_ns()
        encoded = json_bytes(frame)
        t2 = perf_counter_ns()
        hottest = max(hottest, (t1 - t0, frame["index"]))
        compute += t1 - t0
        encode += t2 - t1
        rows.append((frame["index"], frame["tick"], encoded))
        for i, key in enumerate(COUNTERS):
            totals[i] += frame[key]
    return Batch(
        os.getpid(), rows, tuple(totals), hottest[1], hottest[0], compute, encode
    )


# Each dedicated child runs a single queue of calls. Never accessed by
# the host process, including its in-process baseline.
_shard = None


def _reset(seed, indices):
    global _shard
    _shard = tuple(Corridor(seed, index) for index in indices)
    return os.getpid()


def _advance_shard():
    return _advance(_shard)


class LocalTeam:
    """Reuse spawned interpreters, assigning every requested worker real work."""

    def __init__(self):
        self.pools = []
        self.direct = ()
        self.active = 0
        self.pids = set()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        for pool in self.pools:
            if exc_type and hasattr(pool, "terminate_workers"):
                pool.terminate_workers()
            else:
                pool.shutdown(wait=True, cancel_futures=True)

    def reset(self, seed, load, workers):
        if not 1 <= workers <= min(load, 32):
            raise ValueError("Choose 1 to 32 workers, at most one per corridor")
        self.active = workers
        self.seed = seed
        self.load = load
        self.tick = 0
        self.direct = ()
        if workers == 1:
            self.direct = tuple(Corridor(seed, i) for i in range(load))
            self.pids = {os.getpid()}
            return
        tasks = []
        for i in range(workers):
            if i >= len(self.pools):
                self.pools.append(
                    ProcessPoolExecutor(
                        max_workers=1, mp_context=multiprocessing.get_context("spawn")
                    )
                )
            # Contiguous, balanced counts avoid pinning one recurring variant
            # to a single worker when the worker count divides the cycle.
            indices = range(load * i // workers, load * (i + 1) // workers)
            tasks.append(self.pools[i].submit(_reset, seed, indices))
        self.pids = {job.result(timeout=60) for job in tasks}
        if len(self.pids) != workers:
            raise RuntimeError("Workers did not initialize independently")

    def advance(self):
        """Time dispatch through ordered publication. Compare and log afterwards."""
        start = perf_counter_ns()
        if self.direct:
            parts = [_advance(self.direct)]
        else:
            jobs = [p.submit(_advance_shard) for p in self.pools[: self.active]]
            parts = [job.result() for job in as_completed(jobs, timeout=60)]
        if len(parts) != self.active or {p.pid for p in parts} != self.pids:
            raise RuntimeError("Missing worker result")
        self.tick += 1
        rows = sorted(row for part in parts for row in part.rows)
        if len(rows) != self.load or any(
            i != index or tick != self.tick for i, (index, tick, _) in enumerate(rows)
        ):
            raise RuntimeError("Missing, duplicate or stale corridor commit")
        totals = dict(
            zip(
                COUNTERS,
                map(sum, zip(*(p.totals for p in parts), strict=True)),
                strict=True,
            )
        )
        # Sorted compact JSON: the only top-level keys are corridors, seed, tick.
        line = (
            b'{"corridors":['
            + b",".join(row[2] for row in rows)
            + b'],"seed":'
            + str(self.seed).encode("ascii")
            + b',"tick":'
            + str(self.tick).encode("ascii")
            + b"}\n"
        )
        elapsed = perf_counter_ns() - start
        slow = max(parts, key=lambda p: p.compute_ns + p.encode_ns)
        hot = max(parts, key=lambda p: p.hot_ns)
        return line, dict(
            tick=self.tick,
            **totals,
            elapsed_ns=elapsed,
            compute_ns=slow.compute_ns,
            encode_ns=slow.encode_ns,
            coordination_ns=elapsed - slow.compute_ns - slow.encode_ns,
            hot_index=hot.hot_index,
            hot_ns=hot.hot_ns,
            bytes=len(line),
        )
