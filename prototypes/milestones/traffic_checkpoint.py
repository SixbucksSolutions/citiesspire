"""Data-only saves at committed turn boundaries for the stock worker replays.

The checkpoint contains the continuing simulation state, never a tape of
future answers. The caller supplies a fresh dispatcher on restoration.
"""

import json
from dataclasses import asdict

import incident
import warning
from corridor import LENGTHS
from detour import Decision, Observation, stock
from motion import PROFILES, STEPS, Body
from replay import Replay
from replay_inputs import ReplayCase
from sim_identity import creation, json_bytes, parse_id, typed_id
from traffic import RUN_LENGTH
from turn import BRIDGE_CAPACITY, TurnGraph, Vehicle, vehicle_id

SCHEMA = "citiesspire.traffic-checkpoint.v2"
LEGACY_SCHEMA = "citiesspire.traffic-checkpoint.v1"
MAX_BYTES = 2 * 1024 * 1024
WARNING_FIELDS = (
    "report_tick",
    "reported_block",
    "arrival_tick",
    "route",
    "departure_tick",
    "departure_substep",
)


def topology(city):
    """The stock map is built at tick zero. Opposite directions are distinct links."""
    return [
        {
            **creation(city.seed, "segment", link, created_tick=0),
            "from": link[0],
            "to": link[1],
            "road_class": link[2],
        }
        for link in sorted(city.roads.links)
    ]


def commit(engine):
    """One simulation-only record. Commands at tick t affect the next turn."""
    event = engine.advance()
    record = engine.snapshot(event)
    tick = record["tick"]
    if tick == 1:
        record["segments"] = topology(engine.city)
    entrants = {v.id: v.slot for v in engine.city.waiting}
    entrants.update((v["id"], v["slot"]) for v in event["crossings"])
    record["created"] = [
        {
            **creation(engine.case.seed, "vehicle", entrants[ident], created_tick=tick),
            "slot": entrants[ident],
        }
        for ident in event["arrivals"]
    ]
    for i, step in enumerate(record["steps"], 1):
        step["substep"] = i
    record.update(
        schema="citiesspire.traffic-turn.v2",
        scenario=engine.case.scenario,
        seed=engine.case.seed,
        commands=engine.inputs.get(tick - 1, []),
    )
    return json_bytes(record) + b"\n"


def _body(body):
    row = {"id": body.trip.id, "front": body.front, "speed": body.speed}
    if isinstance(body, incident.LaneBody):
        row.update(lane=body.lane, lateral=body.lateral)
    return row


def checkpoint(engine):
    """Serialize just the supported built-in configurations. No mod callbacks."""
    city, flow, freeway = engine.city, engine.flow, engine.freeway
    if (
        type(city.graph) is not TurnGraph
        or city.graph.models != incident.incident_models()
    ):
        raise ValueError("Only the built-in traffic graph models support checkpoints")
    if type(freeway) is not incident.IncidentFlow:
        raise ValueError("Unsupported freeway model")
    fork = None
    if flow is not freeway:
        if (
            type(flow) is not warning.WarningFlow
            or flow.policy is not stock
            or flow.controller is not None
            or flow.automatic_closure
        ):
            raise ValueError("Only the stock warning model supports checkpoints")
        fork = {key: getattr(flow, key) for key in WARNING_FIELDS}
        fork.update(
            surface=[_body(b) for b in flow.surface],
            observation=asdict(flow.observation) if flow.observation else None,
            decision=asdict(flow.decision) if flow.decision else None,
        )
    return json_bytes(
        {
            "schema": SCHEMA,
            "tick": city.tick,
            "inputs": asdict(engine.case),
            "segments": topology(city),
            "graph": city.graph.definition(),
            "model": {
                "steps": STEPS,
                "bridge_capacity": BRIDGE_CAPACITY,
                "lengths": LENGTHS,
                "profiles": {k: asdict(profile) for k, profile in PROFILES.items()},
                "gap": incident.GAP,
                "closure": [
                    incident.BLOCK_START,
                    incident.BLOCK_END,
                    incident.HOLD,
                    incident.MERGE,
                ],
                "fork_tick": warning.FORK_TICK,
            },
            "waiting": [v._asdict() for v in city.waiting],
            "freeway": {
                "requested": freeway.requested,
                "blocked": freeway.blocked,
                "turn": freeway._turn,
                "grant": freeway._grant,
                "admission": freeway._admission,
                "held": sorted(freeway._held),
                "merges": freeway.merges,
                "bodies": [_body(b) for b in freeway.bodies],
            },
            "fork": fork,
            "metrics": engine.stats.export_state(),
            "milestones": city.milestones.export_state(),
        }
    )


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError("Invalid checkpoint counter")
    return value


def _identities(state, *, legacy):
    """Validate every entity reference; migrate only named v1 identity fields.

    Arbitrary strings (commands, model names, rule IDs) are never rewritten.
    Canonical input plus the final serialization check preserves the old strict
    rejection of unknown fields, duplicate keys and reordered collections.
    """

    def identity(value, kind="vehicle"):
        parsed = parse_id(value, kind, legacy=legacy)
        if legacy and value != str(parsed):
            raise ValueError("Expected a canonical legacy identity")
        return typed_id(kind, parsed)

    for row in state["segments"]:
        row["id"] = identity(row["id"], "segment")
    for row in state["waiting"]:
        row["id"] = identity(row["id"])
    freeway = state["freeway"]
    for row in freeway["bodies"]:
        row["id"] = identity(row["id"])
    freeway["held"] = [identity(value) for value in freeway["held"]]
    if freeway["grant"] is not None:
        freeway["grant"] = identity(freeway["grant"])
    fork = state["fork"]
    if fork is not None:
        for row in fork["surface"]:
            row["id"] = identity(row["id"])
        if fork["observation"] is not None:
            observation = fork["observation"]
            observation["vehicle_id"] = identity(observation["vehicle_id"])
    metrics = state["metrics"]
    for entry in metrics["demand"]:
        entry[1] = [identity(value) for value in entry[1]]
    metrics["visits"] = {
        identity(value): roads for value, roads in metrics["visits"].items()
    }
    metrics["finished"] = [identity(value) for value in metrics["finished"]]


def _load(data, dispatch):
    state = json.loads(data)
    if json_bytes(state) != data:
        raise ValueError("Noncanonical checkpoint encoding")
    legacy = state["schema"] == LEGACY_SCHEMA
    if legacy:
        state["schema"] = SCHEMA
    if state["schema"] != SCHEMA:
        raise ValueError("Unsupported checkpoint format")
    _identities(state, legacy=legacy)
    canonical = json_bytes(state)
    tick = _integer(state["tick"], RUN_LENGTH)
    spec = state["inputs"]
    if type(spec["seed"]) is not int or type(spec["name"]) is not str:
        raise ValueError("Invalid replay inputs")
    case = ReplayCase(
        spec["name"],
        spec["seed"],
        spec["scenario"],
        tuple((t, cmd) for t, cmd in spec["commands"]),
    )
    engine = Replay(case, dispatch)
    city, flow, freeway = engine.city, engine.flow, engine.freeway
    city.tick = tick
    engine.stats.restore_state(state["metrics"])
    city.milestones.restore_state(state["milestones"])
    if engine.stats.current_tick != tick or city.milestones.next_check <= tick:
        raise ValueError("Inconsistent saved turn")
    city.waiting = tuple(Vehicle(**v) for v in state["waiting"])
    waiting = {v.id: v for v in city.waiting}
    ids = [ident for _, arrivals in engine.stats.demand[1] for ident in arrivals]
    finished = set(state["metrics"]["finished"])
    if (
        len(ids) != len(set(ids))
        or len(waiting) != len(city.waiting)
        or set(ids) != finished | waiting.keys()
        or finished & waiting.keys()
        or engine.stats.current.completed != len(finished)
    ):
        raise ValueError("Saved demand does not match vehicle state")
    for v in city.waiting:
        if (
            type(v.slot) is not int
            or v.slot < 0
            or vehicle_id(case.seed, v.slot) != v.id
            or v.kind not in PROFILES
            or v.origin != "us101"
        ):
            raise ValueError("Invalid saved vehicle")

    on_map = set()

    def load_body(row, road):
        v = waiting[row["id"]]
        if v.id in on_map:
            raise ValueError("Duplicate vehicle")
        on_map.add(v.id)
        front = _integer(row["front"], LENGTHS[road] - 1)
        speed = _integer(row["speed"], PROFILES[v.kind].top_speed)
        if front < PROFILES[v.kind].length:
            raise ValueError("Invalid vehicle position")
        if road == "surface":
            return Body(v, front, speed)
        lane = _integer(row["lane"], 1)
        lateral = row["lateral"]
        if type(lateral) not in (int, float) or lateral not in (0, 0.25, 0.5, 0.75, 1):
            raise ValueError("Invalid saved lane position")
        return incident.LaneBody(v, front, speed, None, lane, lateral)

    f = state["freeway"]
    freeway.bodies = [load_body(row, "freeway") for row in f["bodies"]]
    if type(f["requested"]) is not bool or type(f["blocked"]) is not bool:
        raise ValueError("Invalid closure state")
    freeway.requested, freeway.blocked = f["requested"], f["blocked"]
    freeway._turn = _integer(f["turn"], 1)
    freeway._admission = _integer(f["admission"], len(ids))
    freeway.merges = _integer(f["merges"], len(ids))
    freeway._held = set(f["held"])
    freeway._grant = f["grant"]
    if not freeway._held <= set(ids) or (
        freeway._grant is not None and freeway._grant not in ids
    ):
        raise ValueError("Unknown vehicle in merge state")
    if flow is not freeway:
        if not isinstance(flow, warning.WarningFlow):
            raise ValueError("Unsupported saved warning model")
        saved = state["fork"]
        flow.tick = tick
        flow.surface = [load_body(row, "surface") for row in saved["surface"]]
        for key in WARNING_FIELDS:
            setattr(flow, key, saved[key])
        if saved["observation"] is not None:
            flow.observation = Observation(**saved["observation"])
            flow.decision = Decision(**saved["decision"])
            if (
                flow.target_id != flow.observation.vehicle_id
                or flow.decision != stock(flow.observation)
                or flow.route != flow.decision.route
            ):
                raise ValueError("Inconsistent saved route choice")
        if flow.departure_substep is not None:
            _integer(flow.departure_substep, STEPS)
        for point in (flow.report_tick, flow.arrival_tick, flow.departure_tick):
            if point is not None:
                _integer(point, tick)
    if on_map != set(state["metrics"]["visits"]):
        raise ValueError("Vehicle occupancy does not match road history")
    # Also checks the initialized model/road definitions, unexpected or
    # duplicate keys, and normalization of ordered collections.
    if checkpoint(engine) != canonical:
        raise ValueError("Noncanonical or incompatible checkpoint")
    return engine


def restore(data, dispatch):
    """Restore canonical v2, or migrate a strictly validated canonical v1 save."""
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("Invalid checkpoint size or encoding")
    try:
        return _load(data, dispatch)
    except (
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise ValueError("Malformed traffic checkpoint") from exc
