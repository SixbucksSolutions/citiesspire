"""Bay Bridge workday. Compare fixed requests from first arrival through last exit."""

import argparse
import hashlib
import json
import struct
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from itertools import zip_longest
from pathlib import Path

from day_demand import DAY, DIRECTIONS, DemandSample, demand, profile
from day_flow import (
    DECK_SECONDS,
    EXIT_SECONDS,
    FEED_SECONDS,
    FREE_SECONDS,
    lane_parts,
    settings,
    simulate,
)
from run_trace import default_directory
from scaling_study import save_mismatch
from sim_identity import json_bytes

STEP = 900
MIDNIGHT = DAY // STEP
HOURS = {"am": (4, 10), "pm": (13, 19), "day": (0, 24)}
WIDTHS = range(1, 7)
SPLITS = tuple((n, n) for n in WIDTHS) + ((4, 2), (2, 4))
# Little-endian, unsigned. One event row per stable (direction, slot) key.
_EVENT = struct.Struct("<8I")


@dataclass(frozen=True, slots=True)
class Frame:
    second: int
    completed: int
    outside: int
    before: int
    after: int
    on_road: int

    def snapshot(self):
        return {
            "completed": self.completed,
            "outside": self.outside,
            "upstream": self.before,
            "downstream": self.after,
            "on_road": self.on_road,
        }


@dataclass(slots=True)
class Metrics:
    count: int = 0
    by_midnight: int = 0
    travel: int = 0
    outside: int = 0
    before: int = 0
    after: int = 0

    @property
    def mean(self):
        return self.travel / (60 * self.count) if self.count else 0.0

    def snapshot(self):
        return {
            "count": self.count,
            "by_midnight": self.by_midnight,
            "travel_s": self.travel,
            "outside_s": self.outside,
            "upstream_s": self.before,
            "downstream_s": self.after,
        }


@dataclass
class Result:
    frames: tuple[Frame, ...]
    groups: dict[str, Metrics]
    finish: int
    digest: str
    trucks: int

    def at(self, index):
        return self.frames[min(index, len(self.frames) - 1)]

    def report(self):
        cut = self.at(MIDNIGHT)
        return {
            "periods": {key: value.snapshot() for key, value in self.groups.items()},
            "trucks": self.trucks,
            "completed": self.frames[-1].completed,
            "midnight": cut.snapshot(),
            "unserved": 0,
            "unfinished_at_midnight": cut.outside + cut.on_road,
            "last_exit_s": self.finish,
            "drain_s": max(0, self.finish - DAY),
            "sample_peak_upstream": max(f.before for f in self.frames),
            "sample_peak_downstream": max(f.after for f in self.frames),
            "events_sha256": self.digest,
        }


def _summarize(requests: Sequence[DemandSample], direction: str, lanes: int) -> Result:
    """Bin each event once. A queue includes [ready, release) at each sample."""
    # Request, admission, ready at deck, entry, ready at far shore, transfer,
    # ready for final exit, completion. Prefix totals reconstruct occupancy.
    bins = [[0] * 8 for _ in range(MIDNIGHT + 1)]
    groups = {key: Metrics() for key in HOURS}
    digest = hashlib.sha256()
    last = trucks = 0
    for j in simulate(requests, direction, lanes):
        r = j.request
        last = j.finished
        trucks += r.truck
        gate = j.admitted + FEED_SECONDS
        shore = j.entered + DECK_SECONDS
        exit_ready = j.received + EXIT_SECONDS
        outside = j.admitted - r.second
        upstream = outside + j.entered - gate
        downstream = j.received - shore + j.finished - exit_ready
        total = last - r.second
        hour = r.second // 3600
        for key, (lo, hi) in HOURS.items():
            if lo <= hour < hi:
                m = groups[key]
                m.count += 1
                m.by_midnight += last <= DAY
                m.travel += total
                m.outside += outside
                m.before += upstream
                m.after += downstream
        while last > (len(bins) - 1) * STEP:
            bins.append([0] * 8)
        for column, t in enumerate(
            (r.second, j.admitted, gate, j.entered, shore, j.received, exit_ready, last)
        ):
            bins[(t + STEP - 1) // STEP][column] += 1
        digest.update(
            _EVENT.pack(
                r.slot,
                r.second,
                r.truck,
                j.lane,
                j.admitted,
                j.entered,
                j.received,
                last,
            )
        )

    frames = []
    cumulative = [0] * 8
    for i, row in enumerate(bins):
        cumulative = [a + b for a, b in zip(cumulative, row, strict=True)]
        requested, admitted, gate, entered, shore, received, exit_ready, done = (
            cumulative
        )
        outside = requested - admitted
        frames.append(
            Frame(
                i * STEP,
                done,
                outside,
                outside + gate - entered,
                shore - received + exit_ready - done,
                admitted - done,
            )
        )
    day = groups["day"]
    if (
        day.count != len(requests)
        or frames[-1].completed != day.count
        or day.travel != FREE_SECONDS * day.count + day.before + day.after
    ):
        raise ValueError("Lost trip or unaccounted travel time")
    return Result(tuple(frames), groups, last, digest.hexdigest(), trucks)


def marginal(cases, direction, period, lanes):
    """Seconds saved per requested trip, including those finishing on later days."""
    if lanes == 1:
        return None
    previous = cases[direction, lanes - 1].groups[period]
    current = cases[direction, lanes].groups[period]
    if current.count != previous.count or not current.count:
        raise ValueError("Expected matched nonempty cohorts")
    return (previous.travel - current.travel) / current.count


class Study:
    """The two decks share no flow, so each directional width runs exactly once."""

    def __init__(self, seed=42):
        self.seed = seed
        self.cases: dict[tuple[str, int], Result] = {}
        for direction in DIRECTIONS:
            requests = demand(seed, direction)
            for n in WIDTHS:
                self.cases[direction, n] = _summarize(requests, direction, n)
        self.end = max(len(c.frames) for c in self.cases.values()) - 1
        self.samples = tuple(i * STEP for i in range(self.end + 1))
        for result in self.cases.values():
            result.frames += tuple(
                replace(result.frames[-1], second=t)
                for t in self.samples[len(result.frames) :]
            )

    def pair(self, west, east):
        if (west, east) not in SPLITS:
            raise ValueError("Unknown lane split")
        return self.cases["west", west], self.cases["east", east]

    def combined(self, west, east):
        a, b = self.pair(west, east)
        first, second = a.groups["day"], b.groups["day"]
        count = first.count + second.count
        done = a.frames[MIDNIGHT].completed + b.frames[MIDNIGHT].completed
        return {
            "west": west,
            "east": east,
            "requested": count,
            "completed_at_midnight": done,
            "unfinished_at_midnight": count - done,
            "last_exit_s": max(a.finish, b.finish),
            "travel_s": first.travel + second.travel,
        }

    def inputs(self):
        return {
            "version": 1,
            "sample_seconds": STEP,
            "request_hours": HOURS,
            "source": "Caltrans 2024 I-80 ALA 1.989, synthetic hourly profile",
            "hourly": {d: profile(d) for d in DIRECTIONS},
            "fixed_requests": True,
        }

    def layout(self):
        return {
            d: {
                "parts": [
                    {**asdict(p), "id": p.id, "created_tick": 0, "created_substep": 0}
                    for p in lane_parts(d, 6)
                ],
                "plans": [settings(d, n) for n in WIDTHS],
            }
            for d in DIRECTIONS
        }

    def frames(self):
        for i, second in enumerate(self.samples):
            yield {
                "second": second,
                **{
                    d: [self.cases[d, n].frames[i].snapshot() for n in WIDTHS]
                    for d in DIRECTIONS
                },
            }

    def summary(self):
        return {
            "directions": {
                d: [self.cases[d, n].report() for n in WIDTHS] for d in DIRECTIONS
            },
            "splits": [self.combined(w, e) for w, e in SPLITS],
        }


def verify(study: Study, directory=None):
    """Regenerate requests, all events and summaries, preserving first divergence."""
    from day_playback import records

    fresh = Study(study.seed)
    matched = 0
    for index, (a, b) in enumerate(
        zip_longest(records(study), records(fresh), fillvalue=b"")
    ):
        if a != b:
            root = (
                directory
                if directory is not None
                else default_directory().parent / "workday-differences"
            )
            evidence = save_mismatch(a, b, index, root=root)
            return {
                "passed": False,
                "matched": matched,
                "total": study.end + 1,
                "difference": evidence,
            }
        matched += 1
    if matched != study.end + 1:
        raise ValueError("Incomplete workday replay")
    return {"passed": True, "matched": matched, "total": matched}


def write_trips(path: Path, seed: int, direction: str, lanes: int):
    """Optional full trip ledger for a single direction and plan."""
    parts = lane_parts(direction, lanes)
    with path.open("xb") as stream:
        for j in simulate(demand(seed, direction), direction, lanes):
            r = j.request
            stream.write(
                json_bytes(
                    {
                        **r.identity(seed, direction),
                        "slot": r.slot,
                        "direction": direction,
                        "seed": seed,
                        "lanes": lanes,
                        "lane_id": parts[j.lane - 1].id,
                        "truck": r.truck,
                        "requested_s": r.second,
                        "admitted_s": j.admitted,
                        "entered_s": j.entered,
                        "received_s": j.received,
                        "finished_s": j.finished,
                    }
                )
                + b"\n"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--trips", type=Path, help="Write a new JSONL ledger and exit")
    parser.add_argument("--direction", choices=DIRECTIONS, default="west")
    parser.add_argument("--lanes", type=int, choices=WIDTHS, default=1)
    args = parser.parse_args()
    if args.trips:
        if args.check:
            parser.error("Run --check separately from --trips")
        write_trips(args.trips, args.seed, args.direction, args.lanes)
        return
    study = Study(args.seed)
    report = {
        "seed": study.seed,
        "inputs": study.inputs(),
        "layout": study.layout(),
        **study.summary(),
        "seconds_saved_per_trip": {
            d: {p: [marginal(study.cases, d, p, n) for n in WIDTHS] for p in HOURS}
            for d in DIRECTIONS
        },
    }
    proof = verify(study) if args.check else None
    if proof:
        report["replay"] = proof
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
    if proof and not proof["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
