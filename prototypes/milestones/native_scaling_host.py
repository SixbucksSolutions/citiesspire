"""Local host metadata and fresh-process measurements for native scaling."""

import ctypes
import json
import os
import struct
import subprocess
import sys
import time
from tempfile import TemporaryFile

from scaling_study import hardware
from state_study import WINDOW, windows_peak

TIMEOUT_SECONDS = 600
MAX_RESULT = 16 * 1024 * 1024


def _classes(data: bytes):
    """Group Windows CPU sets by EfficiencyClass, counting SMT cores once.

    SYSTEM_CPU_SET_INFORMATION (winnt.h) is variable length. CoreIndex is
    group-relative. Retain only counts, never CPU, core or group identifiers.
    https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-system_cpu_set_information
    """
    cores = {}
    threads = {}
    offset = 0
    while offset < len(data):
        if len(data) - offset < 8:
            return None
        size, kind = struct.unpack_from("<II", data, offset)
        if size < 8 or offset + size > len(data):
            return None
        if kind == 0:  # CpuSetInformation
            if size < 32:
                return None
            group, core, level = struct.unpack_from("<HxBxxB", data, offset + 12)
            cores.setdefault(level, set()).add((group, core))
            threads[level] = threads.get(level, 0) + 1
        offset += size
    return [
        {
            "class": level,
            "physical_cores": len(cores[level]),
            "logical_processors": threads[level],
        }
        for level in sorted(cores)
    ] or None


def _windows_classes():
    from ctypes import wintypes

    query = ctypes.WinDLL("kernel32").GetSystemCpuSetInformation
    query.argtypes = [
        ctypes.c_void_p,
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
        wintypes.HANDLE,
        wintypes.ULONG,
    ]
    query.restype = wintypes.BOOL
    length = wintypes.ULONG()
    query(None, 0, ctypes.byref(length), None, 0)
    if not length.value:
        return None
    buffer = ctypes.create_string_buffer(length.value)
    if not query(buffer, len(buffer), ctypes.byref(length), None, 0):
        return None
    return _classes(buffer.raw[: length.value])


def _affinity():
    """Read the inherited CPU limit without changing any process or thread."""
    if sys.platform == "win32":
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        query = kernel.GetProcessAffinityMask
        mask = ctypes.POINTER(ctypes.c_size_t)
        query.argtypes = [wintypes.HANDLE, mask, mask]
        query.restype = wintypes.BOOL
        process, system = ctypes.c_size_t(), ctypes.c_size_t()
        if query(
            kernel.GetCurrentProcess(), ctypes.byref(process), ctypes.byref(system)
        ):
            return process.value.bit_count() or None
    elif hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0)) or None
    return None


def host():
    """Inventory is system-wide. Worker limits use the process view, capped at 64."""
    info = hardware()
    try:
        affinity = _affinity()
    except AttributeError, OSError:
        affinity = None
    try:
        classes = _windows_classes() if sys.platform == "win32" else None
    except AttributeError, OSError:
        classes = None
    if classes and info["physical_cores"] is None:
        info["physical_cores"] = sum(group["physical_cores"] for group in classes)
    counts = [n for n in (info["available_processors"], affinity) if n]
    return {
        **info,
        "affinity_processors": affinity,
        "worker_limit": min(64, min(counts, default=1)),
        "efficiency_classes": classes,
        "placement": (
            "Inherited affinity, no pinning requested. Scheduler placement unobserved. "
            "Efficiency classes describe the system, including cores outside process affinity."
        ),
        "peak_source": {
            "win32": "child lifetime peak working set",
            "linux": "child lifetime peak RSS (wait4)",
        }.get(sys.platform),
    }


def _wait(process):
    if sys.platform == "linux" and hasattr(os, "wait4"):
        # Reap this PID directly. RUSAGE_CHILDREN also includes previous trials.
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while True:
            pid, status, usage = os.wait4(process.pid, os.WNOHANG)
            if pid:
                process.returncode = os.waitstatus_to_exitcode(status)
                return int(usage.ru_maxrss) * 1024 or None
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(process.args, TIMEOUT_SECONDS)
            time.sleep(0.001)
    process.wait(timeout=TIMEOUT_SECONDS)
    return None


def _windows_peak(process):
    try:
        return windows_peak(int(process._handle))
    except AttributeError, OSError, RuntimeError:
        return None


def _invalid_constant(value):
    raise ValueError(f"Non-finite native result: {value}")


def invoke(args):
    """Run a fresh child. Elapsed time includes launch, output and shutdown."""
    # Files let wait4 collect usage without deadlocking on full pipes.
    with TemporaryFile() as output, TemporaryFile() as errors:
        start = time.perf_counter_ns()
        with subprocess.Popen(
            args, stdout=output, stderr=errors, creationflags=WINDOW
        ) as process:
            try:
                peak = _wait(process)
            except subprocess.TimeoutExpired:
                process.kill()
                raise RuntimeError("Native scaling process timed out") from None
            elapsed = time.perf_counter_ns() - start
            if process.returncode:
                errors.seek(0)
                raise RuntimeError(
                    f"Native scaling process exited {process.returncode}: "
                    + errors.read(240).decode(errors="replace")
                )
            if sys.platform == "win32":
                peak = _windows_peak(process)
        output.seek(0)
        data = output.read(MAX_RESULT + 1)
    if len(data) > MAX_RESULT:
        raise ValueError("Oversized native scaling result")
    result = json.loads(data, parse_constant=_invalid_constant)
    if not isinstance(result, dict):
        raise TypeError("Expected a native scaling result object")
    return result, peak, elapsed
