"""One bounded command stream for integrated client replay, independent of Tk.

Each command starts a fresh accepted case on its original local clock. All
vehicles, decisions and events come from those models, including both arms
of the pass. See ../../docs/client-replay.md for units and ordering.
"""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from heapq import merge
from time import perf_counter_ns

import diversion_study
import loop_study
import passing_study
import twoway_study
from choice_flow import STEPS, LeaderLookup, PythonLookup
from fixture_format import MAX_INTEGER, parse
from sim_identity import json_bytes, parse_id
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream

MODEL = "client-replay-v001"
CASES = ("merge", "pass", "detour", "isolated", "bridge")
STAGES = ("simulation", "samples", "projection", "encoding")


def commands(seed=42, *, warning=32):
    if (
        type(seed) is not int
        or abs(seed) > MAX_INTEGER
        or type(warning) is not int
        or warning not in (28, 32)
    ):
        raise ValueError("Expected an exact seed and warning after tick 28 or 32")
    return json_bytes(
        {
            "model": MODEL,
            "seed": seed,
            "steps_per_tick": STEPS,
            "commands": [
                {"case": "merge"},
                {"case": "pass", "allow_pass": True},
                {"case": "detour", "mode": "detour", "warn_after_tick": warning},
                {"case": "isolated", "mode": "isolated", "warn_after_tick": warning},
                {"case": "bridge"},
            ],
        }
    )


def decode(stream: bytes):
    """Accept only this suite in its defined order, with one shared warning clock."""
    doc = parse(stream)
    try:
        expected = commands(doc["seed"], warning=doc["commands"][2]["warn_after_tick"])
    except (IndexError, TypeError, KeyError) as exc:
        raise ValueError("Missing replay command") from exc
    if json_bytes(doc) != expected:
        raise ValueError("Unsupported command sequence")
    return doc


def execute(cmd, seed, factory):
    match cmd["case"]:
        case "merge":
            return loop_study.Run(factory(), seed)
        case "pass":
            return passing_study.Pair(seed, cmd["allow_pass"], factory)
        case "detour" | "isolated":
            return diversion_study.Run(
                factory(), seed, cmd["mode"], late=cmd["warn_after_tick"] == 32
            )
        case "bridge":
            return twoway_study.Run(seed, factory=factory, workers=1)
        case _:
            raise ValueError("Unknown reference case")


def hold(case, run):
    """Presentation stops are derived from case events and never serialized."""
    match case:
        case "merge":
            return run.trial.holds["queue"]
        case "pass":
            return passing_study.stops(run.current)["dual"]
        case "detour":
            return diversion_study.stops(run)["surface"]
        case "isolated":
            return diversion_study.stops(run)["waiting"]
        case "bridge":
            return twoway_study.stops(run)["crossing"]
        case _:
            raise ValueError("Unknown case")


def frames(case, run):
    for step in range(run.end + 1):
        yield {
            "case": case,
            "local_step": step,
            "substep": step % STEPS,
            "frame": run.sample(step),
        }


def project(seed, setup, samples):
    """Headless producer. The window independently uses RunTrace on its samples."""
    stream = TurnStream()
    host = {
        "schema": SCHEMA,
        "seed": seed,
        "demo": True,
        "session_id": new_session_id(),
        "run_id": new_run_id(),
    }
    stream.consume(dict(host, event="run_start", tick=0, **setup))
    for tick, sample in enumerate(samples):
        row = stream.consume(dict(host, event="client_frame", tick=tick, sample=sample))
        if row is None:
            raise ValueError("Missing committed record")
        yield row


def identities(manifests, samples):
    """Verify actual moving bodies against each command's own demand manifest."""
    lookup = {}
    for case, setup in manifests.items():
        demand = setup["demand"]
        slots = {r["slot"]: r["id"] for r in demand}
        if len(slots) != len(demand) or len(set(slots.values())) != len(demand):
            raise ValueError("Duplicate trip identity")
        for identity in slots.values():
            parse_id(identity, "vehicle")
        lookup[case] = slots
    if lookup["merge"] != lookup["pass"] or lookup["detour"] != lookup["isolated"]:
        raise ValueError("Matched demand changed")
    seen = set()
    for s in samples:
        case = s["case"]
        frame = s["frame"]
        for arm in (
            (frame["baseline"], frame["candidate"]) if case == "pass" else (frame,)
        ):
            if arm is None:
                continue
            for row in arm["vehicles"]:
                if row["id"] != lookup[case][row["slot"]]:
                    raise ValueError("Moving identity differs from request")
                seen.add((case, row["slot"]))
    if seen != {(case, slot) for case, slots in lookup.items() for slot in slots}:
        raise ValueError("Unseen trip")
    return lookup


class Run:
    """Execute, extract, project and encode once. Only the leader lookup varies."""

    def __init__(
        self, stream: bytes, factory: Callable[[], LeaderLookup] = PythonLookup
    ):
        doc = decode(stream)
        self.seed = doc["seed"]
        start = perf_counter_ns()
        runs = {
            cmd["case"]: execute(cmd, self.seed, factory) for cmd in doc["commands"]
        }
        manifests = {case: run.setup() for case, run in runs.items()}
        self.end = sum(run.end + 1 for run in runs.values()) - 1
        self.setup = {
            "scenario": "client_replay",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "inputs": doc,
            "variants": manifests,
        }
        built = perf_counter_ns()
        self.samples = [f for case, run in runs.items() for f in frames(case, run)]
        sampled = perf_counter_ns()
        projected = list(project(self.seed, self.setup, self.samples))
        projected_at = perf_counter_ns()
        self.records = [json_bytes(turn) + b"\n" for turn in projected]
        encoded = perf_counter_ns()
        self.times_ns = {
            "simulation": built - start,
            "samples": sampled - built,
            "projection": projected_at - sampled,
            "encoding": encoded - projected_at,
            "total": encoded - start,
        }
        self.ids = identities(manifests, self.samples)
        self.holds = {}
        self.queries = []
        offset = 0
        for case, run in runs.items():
            self.holds[case] = offset + hold(case, run)
            # Both arms use the same local clock. Preserve baseline-first ties.
            queries = (
                merge(run.base.queries, run.current.queries, key=lambda q: q.step)
                if isinstance(run, passing_study.Pair)
                else run.queries
            )
            self.queries.extend(replace(q, step=offset + q.step) for q in queries)
            offset += run.end + 1
        self.holds["final"] = self.end

    def turns(self):
        yield from self.records

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Invalid replay step")
        return deepcopy(self.samples[step])
