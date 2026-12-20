"""Portable guided Bay Bridge inputs and real headless accepted-turn replay.

The reference is the #0002 surface + I-280 run, adding freeway after tick 40.
Only the freeway build time is editable; other model facts are checked exactly.
"""

from collections import Counter
from dataclasses import asdict

from corridor import LENGTHS, PATHS
from demo import two_way
from fixture_format import require_shape
from motion import GAP, PROFILES, STEPS, STOP_LINE, TrafficFlow
from queue_record import tick_snapshot
from road_metrics import TrafficStats
from sim_identity import entity_id, json_bytes
from trace_ids import SCHEMA
from traffic import RUN_LENGTH, City
from turn import MODELS, SLOTS_PER_TICK, Model, TurnGraph, Vehicle, candidate
from turn_export import TurnStream

EDITABLE = ("inputs", "commands", 2, "after_tick")


def make(case: str, seed: int) -> dict:
    """Expand the stable seeded demand into explicit input requests."""
    if case != "queue" or type(seed) is not int:
        raise ValueError("unsupported queue case or seed")
    requests = []
    for slot in range(RUN_LENGTH * SLOTS_PER_TICK):
        trip = candidate(seed, slot)
        if trip is not None:
            requests.append(
                dict(
                    trip._asdict(),
                    created_tick=slot // SLOTS_PER_TICK + 1,
                    created_substep=0,
                    creation_key=slot,
                    eligible_routes=["surface", "freeway"],
                )
            )
    return {
        "units": {
            "distance": "logical map pixels",
            "speed": "logical map pixels per substep",
            "acceleration": "logical map pixels per substep squared",
            "substeps_per_tick": STEPS,
            "coordinates": "integer schematic pixels; Euclidean length rounded nearest even",
            "diagnostics": "original binary64 centerline interpolation",
        },
        "creation": {
            "world": "peninsula",
            "vehicle_identity": "vehicle-id-v1/{seed}/{slot}",
            "roads": {name: entity_id(seed, "road", name) for name in PATHS},
        },
        "paths": {
            name: {
                "points": [list(p) for p in points],
                "length": LENGTHS[name],
                "lanes": 1,
            }
            for name, points in PATHS.items()
        },
        "order": [
            "apply commands after committed tick",
            "generate explicit requests in slot order",
            "admit connected gateways",
            "join previous waiting queue",
            "advance twelve deterministic motion substeps",
            "resolve crossings and remaining queue",
            "commit milestones and road statistics",
            "project original tick_snapshot as canonical turn v2",
        ],
        "inputs": {
            "model": "guided-bridge-queue.v1",
            "demand_model": "trip-v1 blake2s two-byte draw; first byte below40; truck second below64",
            "ticks": RUN_LENGTH,
            "slots_per_tick": SLOTS_PER_TICK,
            "profiles": {kind: asdict(profile) for kind, profile in PROFILES.items()},
            "gap": GAP,
            "stop_line": STOP_LINE,
            "surface_speed_limit": 6,
            "surface_capacity": 1,
            "freeway_capacity": 2,
            "graph": TurnGraph.load().definition(),
            "commands": [
                {
                    "after_tick": 0,
                    "build": "surface",
                    "directed_edges": [
                        list(edge)
                        for edge in two_way("us101", "junction", "freeway")
                        + two_way("junction", "bay_bridge", "surface")
                    ],
                },
                {
                    "after_tick": 0,
                    "build": "ramp",
                    "directed_edges": [
                        list(edge) for edge in two_way("i280", "junction", "ramp")
                    ],
                },
                {
                    "after_tick": 40,
                    "build": "freeway",
                    "directed_edges": [
                        list(edge)
                        for edge in two_way("us101", "junction", "freeway")
                        + two_way("junction", "bay_bridge", "freeway")
                    ],
                },
            ],
            "requests": requests,
        },
    }


def validate(case: str, seed: int, body: dict) -> None:
    """Reject unsupported fixed facts and malformed build timing."""
    after = require_shape(body, make(case, seed), EDITABLE)
    if not 1 <= after < RUN_LENGTH:
        raise ValueError("freeway build must follow a committed tick before the end")


def change(case: str, body: dict) -> None:
    """Delay the freeway opening four ticks in the caller's isolated copy."""
    if case != "queue":
        raise ValueError("unsupported queue case")
    body["inputs"]["commands"][2]["after_tick"] = 44


def run(case: str, seed: int, body: dict, *, drain: bool = False):
    """Replay the pinned case, optionally clearing its remaining demand afterwards."""
    validate(case, seed, body)
    inputs = body["inputs"]
    requests = inputs["requests"]

    def demand(_seed, tick, *, dispatch):
        return tuple(
            Vehicle(row["slot"], row["origin"], row["kind"], row["id"])
            for row in requests
            if row["created_tick"] == tick
        )

    models = dict(MODELS)
    models["regional_demand"] = Model("demand", ("seed", "tick"), demand, batched=True)
    city = City(seed, interactive=True)
    city.graph = TurnGraph(inputs["graph"], models)
    flow = TrafficFlow()
    stats = TrafficStats(seed)
    crossed = Counter()
    history = []
    built = set()
    earned = set()
    projector = TurnStream()
    identity = {
        "schema": SCHEMA,
        "session_id": "session_00000000-0000-7000-8000-000000000001",
        "run_id": "run_00000000-0000-7000-8000-000000000002",
        "seed": seed,
        "demo": True,
    }
    projector.consume(dict(identity, event="run_start", tick=0))
    horizon = inputs["ticks"]
    while city.tick < horizon or (drain and city.waiting):
        after = city.tick
        if after >= horizon + 2 * len(requests):
            raise ValueError("Queue failed to clear within the bounded drain")
        for command in inputs["commands"]:
            if command["after_tick"] == after:
                if not city.build(command["build"]):
                    raise ValueError("fixture build did not change topology")
                built.add(command["build"])
        if flow.frames:
            history.append(max(sample.queued for sample in flow.frames))
            crossed.update(trip.kind for trip in flow.frames[-1].departures)
        event = city.step(lambda work, items: work(items), flow=flow)
        stats.record(city.tick, flow.frames, event["arrivals"])
        earned.update(event["awards"])
        payload = tick_snapshot(
            city, flow, stats, crossed, history, built, earned, event
        )
        record = projector.consume(
            dict(identity, event="tick_snapshot", tick=city.tick, **payload)
        )
        if record is None:
            raise ValueError("missing committed queue record")
        yield json_bytes(record) + b"\n"
