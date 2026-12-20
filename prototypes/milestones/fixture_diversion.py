"""Input-only stock last-exit replay; accepted traffic-turn.v2 bytes stay intact."""

from contextlib import ExitStack
from dataclasses import asdict

import incident
import warning
from corridor import LENGTHS
from fixture_format import require_shape
from motion import GAP, PROFILES, STEPS
from replay import Replay, Workers
from replay_inputs import ReplayCase, suite
from sim_identity import creation
from traffic import RUN_LENGTH
from traffic_checkpoint import commit, topology
from turn import BRIDGE_CAPACITY, Model, TurnGraph, Vehicle

EDITABLE = ("inputs", "commands", 3, "after_tick")


def make(case: str, seed: int) -> dict:
    """Expand every issued request; no expected records enter this document."""
    if case != "diversion" or type(seed) is not int:
        raise ValueError("Unsupported diversion fixture")
    city = incident.make_city(seed, include_surface=True)
    requests = []
    for tick in range(1, RUN_LENGTH + 1):
        for trip in incident.demand(seed, tick):
            requests.append(
                {
                    **trip._asdict(),
                    **creation(seed, "vehicle", trip.slot, created_tick=tick),
                    "key": trip.slot,
                    "eligible_routes": ["surface", "freeway"],
                }
            )
    return {
        "units": {
            "distance": "integer logical map pixels; schematic, not calibrated",
            "speed": "pixels per substep",
            "acceleration": "pixels per substep squared",
            "time": "integer city tick with ordered substeps 1..12",
            "lateral": "lane coordinate; committed binary64 quarters",
        },
        "creation": {
            "world": "peninsula",
            "vehicle_key": "integer departure slot; vehicle-id-v1",
            "segment_key": "ordered [from,to,road_class]; entity-v1",
            "requests": requests,
        },
        "paths": {
            "segments": topology(city),
            "lengths": dict(LENGTHS),
            "lanes": {"surface": [0], "freeway": [0, 1]},
            "fork": "junction; both routes end at bay_bridge",
        },
        "order": [
            "apply commands after committed tick",
            "generate demand sorted by slot",
            "admit connected origins and append waiting",
            "choose marked route once at fork tick",
            "advance ordered physical substeps with shared crossing capacity",
            "commit snapshot and creation records",
        ],
        "inputs": {
            "model": "stock-last-exit.v1",
            "scenario": "last_exit",
            "turns": RUN_LENGTH,
            "steps_per_turn": STEPS,
            "commands": [
                {"after_tick": tick, "action": action}
                for tick, action in suite(seed)[2].commands
            ],
            "profiles": {kind: asdict(profile) for kind, profile in PROFILES.items()},
            "gap": GAP,
            "surface_speed_limit": 6,
            "bridge_capacity": BRIDGE_CAPACITY,
            "closure": {
                "start": incident.BLOCK_START,
                "end": incident.BLOCK_END,
                "hold": incident.HOLD,
                "merge": incident.MERGE,
            },
            "target_slot": warning.WarningFlow.target_slot,
            "fork_tick": warning.FORK_TICK,
            "background_surface_slot_divisor": 8,
            "policy": "stock: divert on known blockage report strictly before fork",
            "graph": city.graph.definition(),
        },
    }


def validate(case: str, seed: int, body: dict) -> None:
    """Only the approved early/late report timing can vary in this family."""
    tick = require_shape(body, make(case, seed), EDITABLE)
    if tick not in (28, 32):
        raise ValueError("Warning must follow tick 28 or tick 32")


def change(case: str, body: dict) -> None:
    if case != "diversion":
        raise ValueError("Unsupported diversion fixture")
    body["inputs"]["commands"][3]["after_tick"] = 32


def run(case: str, seed: int, body: dict):
    """Execute loaded commands and requests, rotating real worker assignments."""
    validate(case, seed, body)
    commands = tuple(
        (row["after_tick"], row["action"]) for row in body["inputs"]["commands"]
    )
    requests = body["creation"]["requests"]

    def demand(seed, tick, *, dispatch):
        def issued(rows):
            return [
                Vehicle(row["slot"], row["origin"], row["kind"], row["id"])
                for row in rows
            ]

        return tuple(
            sorted(
                dispatch(issued, [r for r in requests if r["created_tick"] == tick]),
                key=lambda trip: trip.slot,
            )
        )

    with ExitStack() as stack:
        workers = Workers(4, stack)
        engine = Replay(
            ReplayCase("Portable diversion", seed, "last_exit", commands),
            workers.dispatch,
        )
        models = incident.incident_models()
        models["incident_demand"] = Model(
            "demand", ("seed", "tick"), demand, batched=True
        )
        engine.city.graph = TurnGraph(body["inputs"]["graph"], models)
        for _ in range(body["inputs"]["turns"]):
            yield commit(engine)
