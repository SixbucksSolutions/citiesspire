"""Compare every native Bay Bridge request to the accepted workday generator."""

import argparse
import hashlib
import json
import subprocess
from contextlib import contextmanager
from copy import deepcopy
from itertools import zip_longest
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from day_demand import AADT, DAY, DIRECTIONS, TRUCK_AADT, WORLD, profile
from intake_study import WINDOW, build
from native_demand_reference import reference
from native_queue_study import compare
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import creation, json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream

INTERVAL = 300
PER_HOUR = 3600 // INTERVAL
END = DAY // INTERVAL
STOPS = {
    "start": 0,
    "first": 1,
    "west_peak": 5 * PER_HOUR,
    "morning": 10 * PER_HOUR,
    "east_peak": 14 * PER_HOUR,
    "evening": 19 * PER_HOUR,
    "final": END,
}


@contextmanager
def native(exe, seed, workers, *, timeout: float = 120, cancel: Event | None = None):
    """Bound pipe reads as well as process exit, even after a partial write."""
    with subprocess.Popen(
        [exe, "--workday", str(workers), "--seed", str(seed)],
        stdout=subprocess.PIPE,
        creationflags=WINDOW,
    ) as process:
        pipe = process.stdout
        assert pipe is not None

        finished = Event()

        def guard():
            # A worker may be stalled mid-line. Wake the blocked reader on
            # cancellation even if no further bytes arrive.
            end = monotonic() + timeout
            while not finished.is_set():
                remaining = end - monotonic()
                if remaining <= 0 or (cancel is not None and cancel.is_set()):
                    process.kill()
                    return
                finished.wait(remaining if cancel is None else min(0.1, remaining))

        def rows():
            for line in pipe:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("Workday check cancelled")
                yield line
            if process.wait():
                raise RuntimeError(f"Native workday failed with {workers} worker(s)")

        monitor = Thread(target=guard, name=f"demand-guard-{workers}")
        monitor.start()
        try:
            yield rows()
        finally:
            finished.set()
            monitor.join()
            # A consumer error can leave a producer blocked on a full pipe.
            if process.poll() is None:
                process.kill()


def checked(expected, one, two, directory):
    """Compare full lines, including order, timestamps, identities and line endings."""
    for number, (ref, first, second) in enumerate(
        zip_longest(expected, one, two, fillvalue=b""), 1
    ):
        if ref != first or ref != second:
            workers, candidate = (1, first) if first != ref else (2, second)
            detail = save_mismatch(ref, candidate, number, root=directory)
            raise ValueError(
                f"Request {number} differs with {workers} worker(s). See {detail['evidence']}"
            )
        yield first


def snapshots(lines, *, legacy_seed=None):
    """Frame k covers [midnight, k * 300). Its digest covers every request so far."""
    hours = {direction: [0] * 24 for direction in DIRECTIONS}
    last = {direction: {} for direction in DIRECTIONS}
    digest = hashlib.sha256()
    cars = trucks = 0

    def frame(step):
        return {
            "until": step * INTERVAL,
            "cars": cars,
            "trucks": trucks,
            "hours": deepcopy(hours),
            "last": deepcopy(last),
            "request_sha256": digest.hexdigest(),
        }

    yield frame(0)
    step = 1
    for line in lines:
        row = json.loads(line)
        second = row["second"]
        if not (step - 1) * INTERVAL <= second < DAY:
            raise ValueError("Request outside the current workday window")
        while second >= step * INTERVAL:
            yield frame(step)
            step += 1
        direction, kind = row["direction"], row["class"]
        hours[direction][second // 3600] += 1
        if kind == "truck":
            trucks += 1
        else:
            cars += 1
        if legacy_seed is not None:
            # Only for saved workdays from before citizen IDs. Rebuild the
            # original role-specific bytes *after* verifying current requests.
            row["driver"] = creation(
                legacy_seed,
                "driver",
                (direction, row["slot"]),
                created_tick=second,
                world=WORLD,
            )
            line = json_bytes(row) + b"\n"
        last[direction][kind] = row
        digest.update(line)
    if (
        cars + trucks != AADT
        or trucks != TRUCK_AADT
        or any(tuple(hours[d]) != profile(d) for d in DIRECTIONS)
    ):
        raise ValueError("Incomplete daily totals or hourly profile")
    for at in range(step, END + 1):
        yield frame(at)


class Study:
    event = "native_demand_frame"
    holds = STOPS
    end = END

    def __init__(
        self, seed=42, *, executable=None, directory=None, cancel=None, _legacy=False
    ):
        self._legacy = _legacy
        self.seed = seed
        expected = reference(seed)
        self.exe = executable or build()
        self.directory = (
            Path(directory)
            if directory is not None
            else (default_directory().parent / "native-demand-differences")
        )
        with (
            native(self.exe, seed, 1, cancel=cancel) as one,
            native(self.exe, seed, 2, cancel=cancel) as two,
        ):
            self.frames = list(
                snapshots(
                    checked(expected, one, two, self.directory),
                    legacy_seed=seed if _legacy else None,
                )
            )
        self.profile = self.frames[-1]["hours"]

    @staticmethod
    def _setup(legacy):
        return {
            "scenario": "native_demand",
            "duration": END,
            "inputs": {
                "seconds_per_frame": INTERVAL,
                "world": WORLD,
                **({} if legacy else {"driver_type": "citizen"}),
                "order": list(DIRECTIONS),
            },
        }

    def setup(self):
        return self._setup(self._legacy)

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Expected a workday frame")
        return deepcopy(self.frames[step])

    def payload(self, step):
        f = self.frames[step]
        return {
            "phase": next((k for k, t in STOPS.items() if t == step), "clock"),
            "until": f["until"],
            "west": sum(f["hours"]["west"]),
            "east": sum(f["hours"]["east"]),
            "cars": f["cars"],
            "trucks": f["trucks"],
            "requests": f["cars"] + f["trucks"],
            "matched": AADT,
            "total": AADT,
            "passed": True,
        }

    def turns(self):
        projector = TurnStream()
        host = {
            "schema": SCHEMA,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "seed": self.seed,
        }
        projector.consume({**host, "event": "run_start", "tick": 0, **self.setup()})
        for step, sample in enumerate(self.frames):
            turn = projector.consume(
                {**host, "event": self.event, "tick": step, "sample": sample}
            )
            yield json_bytes(turn) + b"\n"

    def verify(self, path, *, cancel=None):
        with Path(path).open("rb") as file:
            # Select the old projection only for that exact setup. Compare
            # the entire saved file including its header in both cases.
            try:
                legacy = json.loads(file.readline(4096))["setup"] == self._setup(
                    legacy=True
                )
            except ValueError, KeyError, TypeError, RecursionError:
                legacy = False
            file.seek(0)
            fresh = Study(
                self.seed,
                executable=self.exe,
                directory=self.directory,
                cancel=cancel,
                _legacy=legacy,
            )
            return compare(fresh.turns(), file, directory=self.directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--check", type=Path, help="Check saved five-minute snapshots")
    args = parser.parse_args()
    study = Study(args.seed)
    result = {
        "seed": args.seed,
        "workers": [1, 2],
        "hourly": study.profile,
        "daily": study.payload(END),
        "sha256": study.frames[-1]["request_sha256"],
    }
    if args.check:
        result["recording"] = study.verify(args.check)
    print(json.dumps(result, indent=2))
    if args.check and not result["recording"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
