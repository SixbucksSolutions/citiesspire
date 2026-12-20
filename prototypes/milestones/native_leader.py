"""Locally compiled, original Rust nearest-leader experiment (never a fallback).

Each lookup owns its ctypes storage. Positions and reservation membership are
mirrored immediately on engine updates; queries cross the ABI once and never
repack the vehicle list. The temporary DLL lives as long as its Library object.
"""

import atexit
import ctypes
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Lock

from choice_flow import Body


class _Row(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_double),
        ("slot", ctypes.c_int64),
        ("lanes", ctypes.c_uint64),
    ]


class Library:
    """A trusted DLL compiled from the adjacent source during this process."""

    def __init__(self, compiler: str):
        self._directory = tempfile.TemporaryDirectory(prefix="citiesspire-leader-")
        self.toolchain = subprocess.run(
            [compiler, "-vV"],
            check=True,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        ).stdout.strip()
        output = Path(self._directory.name) / "native_leader.dll"
        subprocess.run(
            [
                compiler,
                "--edition=2024",
                "--crate-type=cdylib",
                "-C",
                "opt-level=3",
                str(Path(__file__).with_suffix(".rs")),
                "-o",
                str(output),
            ],
            check=True,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        self._dll = ctypes.CDLL(str(output))
        self._nearest = self._dll.nearest
        self._nearest.argtypes = [
            ctypes.POINTER(_Row),
            ctypes.c_size_t,
            ctypes.c_size_t,
            ctypes.c_double,
            ctypes.c_uint64,
        ]
        self._nearest.restype = ctypes.c_ssize_t
        # Windows locks loaded DLL files. Release only at process shutdown,
        # before TemporaryDirectory's earlier-registered finalizer runs.
        atexit.register(self._shutdown)

    def _shutdown(self):
        if sys.platform == "win32":
            from _ctypes import FreeLibrary

            FreeLibrary(self._dll._handle)
        self._directory.cleanup()

    def lookup(self):
        return Lookup(self)


class Lookup:
    """Per-trial mirror; engine calls must be serialized within each trial."""

    def __init__(self, library: Library):
        self.library = library
        self._rows = (_Row * 1)()
        self._bodies: list[Body] = []
        self._indices: dict[int, int] = {}

    def begin_step(self, step: int, cars: list[Body]) -> None:
        self._bodies = list(cars)
        count = len(cars)
        if len(self._rows) < max(1, count):
            self._rows = (_Row * max(1, count * 2))()
        self._indices = {}
        for index, body in enumerate(cars):
            slot = body.trip["slot"]
            if type(slot) is not int or not -(1 << 63) <= slot < (1 << 63):
                raise ValueError("Native lookup requires signed 64-bit integer slots")
            if slot in self._indices:
                raise ValueError("Native lookup requires unique slots")
            self._indices[slot] = index
            self._rows[index].slot = slot
            self.update(body)

    def update(self, body: Body) -> None:
        row = self._rows[self._indices[body.trip["slot"]]]
        row.x = body.x
        if not 0 <= body.lane < 64 or (
            body.target is not None and not 0 <= body.target < 64
        ):
            raise ValueError("Native lookup lane must be between 0 and 63")
        row.lanes = (1 << body.lane) | (0 if body.target is None else 1 << body.target)

    def remove(self, body: Body) -> None:
        self._rows[self._indices[body.trip["slot"]]].lanes = 0

    def find(self, body: Body, cars: list[Body], lane: int) -> Body | None:
        if not 0 <= lane < 64:
            raise ValueError("Native lookup lane must be between 0 and 63")
        index = self.library._nearest(
            self._rows,
            len(self._bodies),
            self._indices[body.trip["slot"]],
            body.x,
            1 << lane,
        )
        return None if index < 0 else self._bodies[index]


_lock = Lock()
_library: Library | None = None


def build() -> Library:
    """Compile once per process; explicit requests fail if Rust is unavailable."""
    global _library
    with _lock:
        if _library is None:
            compiler = shutil.which("rustc")
            if compiler is None:
                raise RuntimeError("Native experiment requires the local Rust compiler")
            _library = Library(compiler)
        return _library
