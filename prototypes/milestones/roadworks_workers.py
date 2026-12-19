"""Persistent local partition execution with deterministic one-tick handoff.

Transfers emitted this tick consume reserved landing slots next tick. Credits
therefore subtract the newly emitted batch from the landing's reported space.
The coordinator and both partitions exchange independent copies of all values.
"""

from __future__ import annotations

import math
import multiprocessing as mp
import os
import time
from copy import deepcopy
from multiprocessing.connection import wait
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from multiprocessing.connection import Connection, PipeConnection

from first_flow import STEPS as SUBSTEPS

DIRECTIONS = ("out", "in")


def _partition(kind, args):
    seed, requests, works, capacity = args
    if kind == "up":
        from roadworks_bridge import Bridge

        return Bridge(seed, requests, works)
    from roadworks_exit import Landing

    return Landing(seed, capacity)


def _worker(connection, kind):
    """A single stateful partition; envelopes never enter simulation output."""
    generation = 0
    tick = 0
    partition = None
    try:
        connection.send(("ready", os.getpid()))
        while True:
            command, new_generation, new_tick, payload = connection.recv()
            if command == "close":
                return
            if command == "reset":
                if new_generation != generation + 1 or new_tick != 0:
                    raise ValueError("Invalid reset generation")
                partition = _partition(kind, payload)
                generation, tick = new_generation, 0
                result = None
            elif command == "advance":
                if (
                    partition is None
                    or new_generation != generation
                    or new_tick != tick + 1
                ):
                    raise ValueError("Invalid advance generation or tick")
                result = partition.advance(new_tick, payload)
                tick = new_tick
            else:
                raise ValueError("Unknown partition command")
            connection.send(("ok", generation, tick, result))
    except EOFError:
        pass
    except Exception as error:  # noqa: BLE001 -- report failure across process boundary
        try:
            connection.send(("error", type(error).__name__, str(error)))
        except EOFError, OSError:
            pass
    finally:
        connection.close()


class Team:
    """Run bridge and landing directly or in two reusable spawned processes.

    Use as a context manager, reset before advancing, and advance consecutive
    integer ticks beginning at one. A failed operation closes the whole team;
    create a new team to recover. ``pids`` identifies the executing processes.
    """

    def __init__(self, workers, *, timeout=10.0):
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("workers must be 1 or 2")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        self.workers = workers
        self.timeout = timeout
        self.pids = set()
        self._connections: list[Connection | PipeConnection] = []
        self._processes = []
        self._partitions = []
        self._entered = False
        self._closed = False
        self._generation = 0
        self._tick = 0
        self._previous = []
        self._credits = {}

    def __enter__(self):
        if self._entered or self._closed:
            raise RuntimeError("Team cannot be entered again")
        self._entered = True
        if self.workers == 1:
            self.pids = {os.getpid()}
            return self
        try:
            context = mp.get_context("spawn")
            for kind in ("up", "down"):
                parent, child = context.Pipe()
                process = context.Process(target=_worker, args=(child, kind))
                self._connections.append(parent)
                self._processes.append(process)
                try:
                    process.start()
                finally:
                    child.close()
            replies = self._receive()
            for reply, process in zip(replies, self._processes, strict=True):
                if reply != ("ready", process.pid):
                    raise RuntimeError("Invalid worker startup response")
                self.pids.add(process.pid)
            if len(self.pids) != 2 or os.getpid() in self.pids:
                raise RuntimeError("Expected two distinct child processes")
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def close(self):
        """Release all owned processes, including failed or unresponsive ones."""
        if self._closed:
            return
        self._closed = True
        for connection in self._connections:
            connection.close()
        for process in self._processes:
            if process.pid is None:
                continue
            process.join(timeout=0.2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=1.0)
            if process.is_alive():
                process.kill()
                process.join(timeout=1.0)
            process.close()
        self._partitions.clear()

    def _require_open(self):
        if not self._entered or self._closed:
            raise RuntimeError("Team must be used inside its context manager")

    def _receive(self):
        deadline = time.monotonic() + self.timeout
        pending = set(self._connections)
        received = {}
        while pending:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Partition response timed out")
            ready = wait(pending, timeout=remaining)
            if not ready:
                raise TimeoutError("Partition response timed out")
            for connection in tuple(pending):
                if connection not in ready:
                    continue
                try:
                    reply = connection.recv()
                except (EOFError, OSError) as error:
                    raise RuntimeError("Partition exited without a response") from error
                if not isinstance(reply, tuple) or not reply:
                    raise RuntimeError("Malformed partition response")
                if reply[0] == "error":
                    raise RuntimeError(f"Partition failed: {reply[1]}: {reply[2]}")
                received[connection] = reply
                pending.remove(connection)
        return [received[connection] for connection in self._connections]

    def _execute(self, command, tick, payloads):
        if self.workers == 1:
            if command == "reset":
                self._partitions = [
                    _partition(kind, deepcopy(payload))
                    for kind, payload in zip(("up", "down"), payloads, strict=True)
                ]
                return [None, None]
            return [
                deepcopy(partition.advance(tick, deepcopy(payload)))
                for partition, payload in zip(self._partitions, payloads, strict=True)
            ]
        # Send both tasks before waiting, so both partitions execute concurrently.
        for connection, payload in zip(self._connections, payloads, strict=True):
            connection.send((command, self._generation, tick, deepcopy(payload)))
        replies = self._receive()
        for reply in replies:
            if len(reply) != 4 or reply[:3] != ("ok", self._generation, tick):
                raise RuntimeError("Stale partition generation or tick")
        return [deepcopy(reply[3]) for reply in replies]

    def reset(self, seed, requests, works, capacity):
        self._require_open()
        try:
            if type(capacity) is not int or capacity < 0:
                raise ValueError("capacity must be a nonnegative integer")
            self._generation += 1
            args = (seed, requests, works, capacity)
            self._execute("reset", 0, [args, args])
            self._tick = 0
            self._capacity = capacity
            self._credits = dict.fromkeys(DIRECTIONS, capacity)
            self._previous = []
        except BaseException:
            self.close()
            raise

    def advance(self, tick):
        self._require_open()
        try:
            if self._generation == 0:
                raise RuntimeError("Reset the team before advancing")
            if type(tick) is not int or tick != self._tick + 1:
                raise ValueError("Advance requires the next consecutive integer tick")
            used = deepcopy(self._credits)
            up, down = self._execute("advance", tick, [used, self._previous])
            if not isinstance(up, dict) or not isinstance(down, dict):
                raise TypeError("Partition results must be dictionaries")
            transfers, free = up.get("transfers"), down.get("free")
            if not isinstance(transfers, list) or not isinstance(free, dict):
                raise TypeError("Expected transfers list and free dictionary")
            counts = dict.fromkeys(DIRECTIONS, 0)
            ids = set()
            for trip in transfers:
                if not isinstance(trip, dict):
                    raise TypeError("Transfer must be a dictionary")
                direction, step = trip.get("direction"), trip.get("transfer_step")
                if (
                    direction not in DIRECTIONS
                    or type(step) is not int
                    or not (tick - 1) * SUBSTEPS < step <= tick * SUBSTEPS
                ):
                    raise ValueError("Invalid transfer direction or substep")
                identity = trip.get("id")
                if identity is None or identity in ids:
                    raise ValueError("Missing or duplicate transfer identity")
                ids.add(identity)
                counts[direction] += 1
            next_credits = {}
            for direction in DIRECTIONS:
                slots = free.get(direction)
                if type(slots) is not int or not 0 <= slots <= self._capacity:
                    raise ValueError("Invalid downstream free capacity")
                if counts[direction] > used[direction] or counts[direction] > slots:
                    raise ValueError("Upstream exceeded reserved landing credits")
                next_credits[direction] = slots - counts[direction]
            self._previous = deepcopy(transfers)
            self._credits = deepcopy(next_credits)
            self._tick = tick
            return deepcopy((up, down, used, next_credits))
        except BaseException:
            self.close()
            raise
