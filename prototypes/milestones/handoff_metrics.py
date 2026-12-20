"""Isolated worker measurements, including interpreter, mirror and trace memory.

Elapsed time covers execute (including worker startup/shutdown), after native
compilation. Peak memory is the process lifetime working-set high water mark
(Windows) or RSS high water mark (Linux), sampled before canonical turn export.
It includes imports and compilation's parent-side overhead, not compiler memory.
"""

import ctypes
import hashlib
import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from time import perf_counter_ns

TIMEOUT_SECONDS = 180


def _digest(turns: Iterable[bytes]) -> str:
    digest = hashlib.sha256()
    for turn in turns:
        digest.update(turn)
    return digest.hexdigest()


def _peak_bytes() -> int:
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak_working_set", ctypes.c_size_t),
                ("working_set", ctypes.c_size_t),
                ("peak_paged_pool", ctypes.c_size_t),
                ("paged_pool", ctypes.c_size_t),
                ("peak_nonpaged_pool", ctypes.c_size_t),
                ("nonpaged_pool", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t),
                ("peak_pagefile", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        query.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        query.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not query(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.peak_working_set
    if sys.platform == "linux":
        import resource

        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    raise RuntimeError("process peak memory measurement requires Windows or Linux")


def _child(workers: int, seed: int) -> dict:
    from handoff_study import execute
    from native_leader import build

    build()
    start = perf_counter_ns()
    run, _audit = execute(workers, seed)
    elapsed_us = (perf_counter_ns() - start) // 1000
    peak_bytes = _peak_bytes()
    return {
        "elapsed_us": elapsed_us,
        "peak_bytes": peak_bytes,
        "digest": _digest(run.turns()),
        "completed": len(run.exits),
    }


def _validate(result: object) -> dict:
    if not isinstance(result, dict) or set(result) != {
        "elapsed_us",
        "peak_bytes",
        "digest",
        "completed",
    }:
        raise ValueError("invalid measurement fields")
    for key in ("elapsed_us", "peak_bytes", "completed"):
        if type(result[key]) is not int or result[key] < 0:
            raise ValueError("invalid measurement count")
    digest = result["digest"]
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(char not in "0123456789abcdef" for char in digest)
    ):
        raise ValueError("invalid measurement digest")
    if result["peak_bytes"] == 0:
        raise ValueError("missing process memory measurement")
    return result


def measure(workers: int, seed: int = 42) -> dict:
    """Measure one fresh child; never reuse worker or process memory state."""
    if type(workers) is not int or workers not in (1, 2):
        raise ValueError("workers must be one or two")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    result = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), str(workers), str(seed)],
        check=True,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    return _validate(json.loads(result.stdout))


if __name__ == "__main__":
    print(json.dumps(_child(int(sys.argv[1]), int(sys.argv[2])), sort_keys=True))
