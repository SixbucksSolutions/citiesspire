"""Check --morning-peak births and minute FIFO reports against the Python models."""

import argparse
import json
from bisect import bisect_left
from pathlib import Path

from day_demand import DIRECTIONS, demand
from day_flow import DECK_SECONDS, EXIT_SECONDS, FEED_SECONDS, simulate
from native_demand_reference import reference
from sim_identity import json_bytes

SEED = 42
START, END = 10_800, 36_000
STEPS = 12
TICKS = (END - START) * STEPS


def _births(quarters: int):
    """Keep #0090's ordering and creation records, adding the fixed path lane."""
    second = START
    batch = []
    for line in reference(SEED):
        row = json.loads(line)
        if row["second"] >= END:
            break
        if row["second"] < START or row["slot"] % 4 >= quarters:
            continue
        while second < row["second"]:
            yield batch
            second += 1
            batch = []
        row["lane"] = row["slot"] % 5 + 1
        batch.append(row)
    while second < END:
        yield batch
        second += 1
        batch = []


def _fifo(direction: str, quarters: int):
    requests = [
        r
        for r in demand(SEED, direction)
        if START <= r.second < END and r.slot % 4 < quarters
    ]
    trips = list(simulate(requests, direction, 5))
    # FIFO preserves order at each station. A public event at t belongs
    # to the next minute, even when the internal clock rounded it up to t.
    admissions = [j.admitted for j in trips]
    entries = [j.entered for j in trips]
    transfers = [j.received for j in trips]
    finishes = [j.finished for j in trips]
    for t in range(START + 60, END + 1, 60):
        requested = bisect_left(requests, t, key=lambda r: r.second)
        admitted = bisect_left(admissions, t)
        offmap = requested - admitted
        gate = bisect_left(admissions, t - FEED_SECONDS) - bisect_left(entries, t)
        shore = bisect_left(entries, t - DECK_SECONDS) - bisect_left(transfers, t)
        arrived = bisect_left(finishes, t)
        exit_queue = bisect_left(transfers, t - EXIT_SECONDS) - arrived
        yield {
            "requested": requested,
            "offmap": offmap,
            "active": admitted - arrived,
            "waiting": offmap + gate + shore + exit_queue,
            "exit_queue": exit_queue,
            "arrived": arrived,
            "unfinished": requested - arrived,
        }


def _sample(frame: dict, percent: int, tick: int) -> dict:
    sample = frame["state"]["sample"]
    second, sub = divmod(tick, STEPS)
    clock = (frame["tick"], frame["substep"], sample["second"], frame["seed"])
    if not all(type(n) is int for n in clock) or clock != (
        tick,
        sub,
        START + second,
        SEED,
    ):
        raise ValueError("wrong tick, substep, second or seed")
    if tick == 0:
        keys = ("percent", "start", "cutoff", "steps_per_tick", "duration")
        setup = [frame["setup"][k] for k in keys]
        if json_bytes(setup) != json_bytes([percent, START, END, STEPS, TICKS - 1]):
            raise ValueError("wrong stage or window")
    return sample


def check(root: Path | str) -> None:
    """Verify each stage independently, stopping at the first differing tick."""
    for quarters in (1, 2, 4):
        percent = quarters * 25
        path = Path(root) / f"peak-{percent}.jsonl"
        births = _births(quarters)
        fifo = [_fifo(direction, quarters) for direction in DIRECTIONS]
        tick = 0
        try:
            with path.open(encoding="utf-8") as stream:
                for tick in range(TICKS):
                    sample = _sample(json.loads(stream.readline()), percent, tick)
                    expected = next(births) if tick % STEPS == 0 else []
                    batch = sample["births"]
                    # Canonical bytes also distinguish integer fields from bools.
                    if (expected or batch != []) and json_bytes(batch) != json_bytes(
                        expected
                    ):
                        raise ValueError("births differ from Python demand")
                    if (tick + 1) % (60 * STEPS) == 0:
                        cutoff = sample["second"] + 1
                        minute = sample["minute"]
                        actual = [minute["second"], minute["fifo"]]
                        report = [cutoff, [next(side) for side in fifo]]
                        if json_bytes(actual) != json_bytes(report):
                            raise ValueError(f"FIFO differs at {cutoff}")
                    elif "minute" in sample:
                        raise ValueError("unexpected minute report")
                if stream.readline():
                    raise ValueError("extra movement after cutoff")
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path.name} at tick {tick}: {exc}") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    try:
        check(parser.parse_args().directory)
    except ValueError as error:
        parser.error(str(error))
    print("All births and 420 FIFO minutes matched Python at 25%, 50% and 100%.")
