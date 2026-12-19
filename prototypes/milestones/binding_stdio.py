"""Replaceable bounded stdio plugin configured only by the trusted host.

This transport executes one peer file with one resolved executable per exchange.
No command, executable or process option comes from observations or replay data.
"""

import math
import os
import shutil
import subprocess
import threading
from pathlib import Path

from binding_wire import (
    MAX_BYTES,
    TIMEOUT,
    WireError,
    _decode,
    _encode,
    _invalid,
    _request,
)


class StdioTransport:
    """Callable dict-to-dict adapter; defaults select the bundled Node example.

    Inject with Session(exchange=StdioTransport(executable, peer, timeout=5.0)).
    Executable and peer are trusted local paths, never fields of the wire message.
    """

    def __init__(
        self,
        executable: str | Path | None = None,
        peer: str | Path | None = None,
        *,
        timeout: float = TIMEOUT,
    ):
        selected = shutil.which("node") if executable is None else str(executable)
        if selected is None:
            raise WireError("runtime", "Node executable is unavailable")
        self.executable = str(Path(selected).resolve())
        self.peer = str(
            (
                Path(__file__).with_name("binding_rule.mjs")
                if peer is None
                else Path(peer)
            ).resolve()
        )
        if (
            type(timeout) not in (float, int)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError("Expected finite positive process timeout")
        self.timeout = timeout

    def __call__(self, request: dict) -> dict:
        _request(request)
        data = _encode(request) + b"\n"
        command = [self.executable, self.peer]
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=flags,
            )
        except OSError:
            raise WireError("runtime", "Unable to start rule process") from None
        output = bytearray()
        oversized = threading.Event()
        io_failed = threading.Event()

        def drain(stream, limit, target=None):
            try:
                total = 0
                while chunk := stream.read(65536):
                    total += len(chunk)
                    if total > limit:
                        oversized.set()
                        process.kill()
                        return
                    if target is not None:
                        target.extend(chunk)
            except OSError:
                io_failed.set()
            finally:
                stream.close()

        def write():
            assert process.stdin is not None
            try:
                process.stdin.write(data)
                process.stdin.flush()
            except OSError:
                io_failed.set()
            finally:
                process.stdin.close()

        assert process.stdout is not None and process.stderr is not None
        workers = [
            threading.Thread(
                target=drain, args=(process.stdout, MAX_BYTES, output), daemon=True
            ),
            threading.Thread(target=drain, args=(process.stderr, 4096), daemon=True),
            threading.Thread(target=write, daemon=True),
        ]
        for worker in workers:
            worker.start()
        timed_out = False
        try:
            process.wait(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                io_failed.set()
        finally:
            for worker in workers:
                worker.join(timeout=1)
                if worker.is_alive():
                    io_failed.set()
        if timed_out:
            raise WireError("timeout", "Rule process exceeded deadline")
        if oversized.is_set():
            _invalid("Rule process exceeded output limit")
        if process.returncode != 0 or io_failed.is_set():
            raise WireError("runtime", "Rule process failed")
        return _decode(bytes(output))
