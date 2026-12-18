"""A small turn graph for deterministic traffic and milestone experiments."""

import hashlib
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple
from uuid import UUID

DEFAULT_GRAPH = Path(__file__).with_name("turn.toml")
APPROACHES = ("us101", "i280")
SLOTS_PER_TICK = 16
BRIDGE_CAPACITY = 2


class Vehicle(NamedTuple):
    slot: int
    origin: str
    kind: str
    id: str

    @classmethod
    def seeded(cls, seed, slot, origin, kind):
        """Build an identified vehicle from its run seed and departure slot."""
        return cls(slot, origin, kind, vehicle_id(seed, slot))


def vehicle_id(seed, slot):
    """Reconstruct a trip identity without consuming demand or traversal state."""
    key = f"vehicle-id-v1/{seed}/{slot}".encode("ascii")
    draw = hashlib.blake2s(key, digest_size=16).digest()
    return str(UUID(bytes=draw, version=4))


def candidate(seed, slot):
    """One stable draw per possible departure, independent of traversal order."""
    key = f"trip-v1/{seed}/{slot}".encode("ascii")
    draw = hashlib.blake2s(key, digest_size=2).digest()
    if draw[0] >= 40:
        return None
    origin = APPROACHES[slot % len(APPROACHES)]
    return Vehicle.seeded(seed, slot, origin, "truck" if draw[1] < 64 else "car")


def regional_demand(seed, tick, *, dispatch):
    def generate(ids):
        trips = []
        for vehicle_id in ids:
            trip = candidate(seed, vehicle_id)
            if trip is not None:
                trips.append(trip)
        return trips

    start = (tick - 1) * SLOTS_PER_TICK
    trips = dispatch(generate, range(start, start + SLOTS_PER_TICK))
    return tuple(sorted(trips, key=lambda v: v.slot))


def connections(roads):
    return frozenset(
        gate for gate in APPROACHES if roads.connected(gate, "bay_bridge", "road")
    )


def admit(demand, open_gateways):
    return tuple(v for v in demand if v.origin in open_gateways)


def join_queue(previous, arrivals):
    return previous + arrivals


def oldest_first(eligible):
    """Demand and the waiting queue retain numeric departure-slot order."""
    return eligible[:BRIDGE_CAPACITY]


def freight_first(eligible):
    ranked = sorted(eligible, key=lambda v: (v.kind != "truck", v.slot))
    return tuple(ranked[:BRIDGE_CAPACITY])


def remaining(eligible, crossings):
    served = set(crossings)
    return tuple(v for v in eligible if v not in served)


@dataclass(frozen=True)
class Model:
    output: str
    inputs: tuple[str, ...]
    run: Callable
    batched: bool = False


MODELS = {
    "regional_demand": Model("demand", ("seed", "tick"), regional_demand, batched=True),
    "connections": Model("gateways", ("roads",), connections),
    "admit": Model("arrivals", ("demand", "gateways"), admit),
    "join_queue": Model("eligible", ("waiting", "arrivals"), join_queue),
    "oldest_first": Model("crossings", ("eligible",), oldest_first),
    "freight_first": Model("crossings", ("eligible",), freight_first),
    "remaining": Model("waiting", ("eligible", "crossings"), remaining),
}
INPUTS = {"tick": "tick", "seed": "seed", "roads": "roads", "previous_queue": "waiting"}


class TurnGraph:
    """Acyclic within a tick. Feedback enters through previous-state inputs."""

    def __init__(self, nodes, models=MODELS):
        if not isinstance(nodes, dict) or not nodes:
            raise ValueError("expected a nonempty table of turn graph nodes")
        kinds = dict(INPUTS)
        bindings = {}
        for name, spec in nodes.items():
            if (
                not isinstance(name, str)
                or not name
                or name in INPUTS
                or not isinstance(spec, list)
                or not spec
                or not all(isinstance(key, str) and key for key in spec)
            ):
                raise ValueError(f"invalid turn graph node {name!r}")
            if spec[0] not in models:
                raise ValueError(f"unknown model {spec[0]!r} for {name}")
            kinds[name] = models[spec[0]].output
            bindings[name] = tuple(spec)
        for required in ("waiting", "crossings", "arrivals"):
            if kinds.get(required) != required:
                raise ValueError(f"missing or invalid {required} output")

        graph = TopologicalSorter()
        for name, (model_id, *args) in bindings.items():
            expected = models[model_id].inputs
            if tuple(kinds.get(key) for key in args) != expected:
                raise ValueError(f"{name} expects inputs {expected}, received {args}")
            graph.add(name, *(key for key in args if key in bindings))
        try:
            graph.prepare()
        except CycleError as error:
            raise ValueError(
                "same-turn cycle: " + " -> ".join(error.args[1])
            ) from error
        waves = []
        while graph.is_active():
            ready = tuple(sorted(graph.get_ready()))
            waves.append(ready)
            graph.done(*ready)
        self.waves = tuple(waves)
        self.bindings = MappingProxyType(bindings)
        self.models = MappingProxyType(dict(models))

    @classmethod
    def load(cls, path=DEFAULT_GRAPH):
        with path.open("rb") as source:
            return cls(tomllib.load(source))

    def definition(self):
        return {name: list(spec) for name, spec in self.bindings.items()}

    def run(
        self, *, tick, seed, roads, previous_queue, dispatch, capacity=None, flow=None
    ):
        outputs = {
            "tick": tick,
            "seed": seed,
            "roads": roads,
            "previous_queue": previous_queue,
        }
        for wave in self.waves:
            for name in wave:
                model_id, *args = self.bindings[name]
                model = self.models[model_id]
                run = (
                    partial(model.run, dispatch=dispatch)
                    if model.batched
                    else model.run
                )
                if flow is not None and name == "crossings":
                    outputs[name] = flow.advance(
                        outputs[args[0]], select=run, roads=roads, capacity=capacity
                    )
                    continue
                outputs[name] = run(*(outputs[key] for key in args))
                if capacity is not None and model.output == "crossings":
                    outputs[name] = outputs[name][:capacity]
        return outputs
