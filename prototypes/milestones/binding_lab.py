"""Bounded fault exercises and batch costs for the portable detour prototype.

Diagnostics and wall-clock measurements are returned separately from all engine
state. Node measurements include one process launch, serialization and adapter
validation per batch; these synthetic forks do not measure a whole traffic turn.
"""

from concurrent.futures import CancelledError
from copy import deepcopy
from statistics import median
from time import perf_counter, sleep

from binding_wire import Session, WireError, node_exchange
from detour import Observation, stock
from sim_identity import entity_id


def _observations(seed: int, size: int) -> list[Observation]:
    """Stable, varied forks cover absent, timely, same-tick and future reports."""
    reports = (None, 29, 30, 31)
    return [
        Observation(
            vehicle_id=entity_id(seed, "vehicle", index, world="binding-lab"),
            slot=index,
            tick=30,
            report_tick=reports[(index + seed) % len(reports)],
            known_blocked=(index // 4 + seed) % 2 == 0,
            surface_count=(index * 7 + seed) % 31,
            freeway_count=(index * 13 + seed) % 97,
        )
        for index in range(size)
    ]


def faults(seed: int, *, stop=None) -> list[dict]:
    """Mutate genuine Node replies and check atomic validation and exact order.

    A transport/runtime error is reported with its actual code, never a passing
    validation result. An unexpected implementation exception propagates.
    """
    observations = _observations(seed, 16)
    expected_decisions = [stock(observation) for observation in observations]
    cases = (
        ("reversed", "matched"),
        ("identical_duplicate", "matched"),
        ("delayed", "matched"),
        ("conflict", "conflict"),
        ("missing", "missing"),
        ("stale_generation", "stale"),
        ("unknown", "unknown"),
        ("bad_envelope", "invalid"),
    )
    results = []
    for case, expected in cases:
        if stop is not None and stop.is_set():
            raise CancelledError
        previous = None

        def exchange(request, case=case):
            nonlocal previous
            reply = node_exchange(request)
            if case == "stale_generation":
                if previous is None:
                    previous = deepcopy(reply)
                    return reply
                return deepcopy(previous)
            items = reply["items"]
            if case == "reversed":
                by_id = {item["id"]: item for item in items}
                reply["items"] = [
                    by_id[item["id"]] for item in reversed(request["items"])
                ]
            elif case == "identical_duplicate":
                items.append(deepcopy(items[0]))
            elif case == "delayed":
                sleep(0.01)
            elif case == "conflict":
                duplicate = deepcopy(items[0])
                duplicate["route"] = (
                    "freeway" if duplicate["route"] == "surface" else "surface"
                )
                items.append(duplicate)
            elif case == "missing":
                items.pop()
            elif case == "unknown":
                duplicate = deepcopy(items[0])
                duplicate["id"] = entity_id(seed, "unknown", 0, world="binding-lab")
                items.append(duplicate)
            elif case == "bad_envelope":
                reply["schema"] = "citiesspire.detour.unsupported"
            return reply

        try:
            session = Session(exchange=exchange, stop=stop)
            if case == "stale_generation":
                if session.decide(observations) != expected_decisions:
                    actual = "mismatch"
                    results.append(
                        {
                            "case": case,
                            "expected": expected,
                            "actual": actual,
                            "passed": False,
                        }
                    )
                    continue
                session.restart()
                if stop is not None and stop.is_set():
                    raise CancelledError
            decisions = session.decide(observations)
            actual = "matched" if decisions == expected_decisions else "mismatch"
        except WireError as error:
            actual = error.code
        results.append(
            {
                "case": case,
                "expected": expected,
                "actual": actual,
                "passed": actual == expected,
            }
        )
    return results


def benchmark(
    seed: int, sizes=(1, 64, 1024, 4096), repeats: int = 3, *, stop=None
) -> list[dict]:
    """Median batch milliseconds and Node microseconds per decision.

    Python measures the stock callback loop. Node includes request construction,
    a one-shot subprocess, wire exchange and validation. Every measured result is
    checked outside its timing interval; any failure aborts the benchmark.
    """
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats must be a positive integer")
    sizes = tuple(sizes)
    if any(type(size) is not int or not 1 <= size <= 4096 for size in sizes):
        raise ValueError("sizes must be integers from 1 through 4096")
    results = []
    for size in sizes:
        observations = _observations(seed, size)
        reference = [stock(observation) for observation in observations]
        python_times = []
        node_times = []
        for _ in range(repeats):
            if stop is not None and stop.is_set():
                raise CancelledError
            started = perf_counter()
            python_decisions = [stock(observation) for observation in observations]
            python_times.append((perf_counter() - started) * 1000)
            session = Session(exchange=node_exchange, stop=stop)
            started = perf_counter()
            node_decisions = session.decide(observations)
            node_times.append((perf_counter() - started) * 1000)
            if python_decisions != reference or node_decisions != reference:
                raise ValueError("batch decisions differ from Python stock order")
        python_ms = median(python_times)
        node_ms = median(node_times)
        results.append(
            {
                "size": size,
                "python_ms": python_ms,
                "node_ms": node_ms,
                "us_each": node_ms * 1000 / size,
                "repeats": repeats,
                "matched": True,
                "timing": "one-shot process plus wire validation",
            }
        )
    return results
