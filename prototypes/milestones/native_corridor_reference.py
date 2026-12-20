"""Independent #0091 record projection from accepted small-case simulations."""

from bisect import bisect_right

from choice_flow import STEPS, PythonLookup
from coverage_network import Corridor
from coverage_probes import Probe
from native_corridor_inventory import SEED, layout
from sim_identity import creation, json_bytes
from spillback_reference import CAPACITY, GATE, SpillbackStudy
from spillback_reference import RELEASE as EAST_RELEASE
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream
from twoway_flow import CHANGE_AT, drive
from twoway_flow import RELEASE as WEST_RELEASE

# Travel distances of #0068 and #0065. The last eastbound stretch is
# schematically divided at the pocket gate and the Oakland branch.
EAST_ENDS = (380.0, 760.0, 900.0, 1280.0, float(GATE), 1430.0, 1500.0)
WEST_ENDS = (220.0, 600.0, 740.0, 1120.0, 1500.0)
# Prescribed #0070 path indices. Preserve the original directional lane
# numbers for the motion cases. Only the section IDs are shared map keys.
EAST = (1, 2, 9)
WEST = (13, 19, 23, 30, 33)
EXTRAS = (0, 3, 8, 11)
POSE = (
    "slot",
    "id",
    "kind",
    "x",
    "y",
    "speed",
    "length",
    "lane",
    "target",
    "lanes",
    "stopped",
)
EVENT = "native_corridor_frame"
SCENARIO = "native_corridor"


def trip(g, r, route):
    slot = r["slot"]
    direction = "west" if slot >= 100 else "east"
    dest = g.paths[WEST[2] if slot == 101 else route][-1]
    return {
        **{
            k: r[k]
            for k in (
                "id",
                "slot",
                "created_tick",
                "created_substep",
                "type",
                "arrival",
                "kind",
            )
        },
        "direction": direction,
        "initial_path": route,
        "destination": dest,
        "driver": creation(
            SEED,
            "citizen",
            (direction, slot),
            created_tick=r["arrival"] // STEPS,
            created_substep=r["arrival"] % STEPS,
            world="native-corridor-v1",
        ),
    }


def locate(graph, vehicle, side):
    routes, ends = (EAST, EAST_ENDS) if side == "east" else (WEST, WEST_ENDS)
    first = min(bisect_right(ends, vehicle["x"] - vehicle["length"]), len(ends) - 1)
    last = min(bisect_right(ends, vehicle["x"]), len(ends) - 1)
    paths = [graph.paths[routes[lane - 1]] for lane in vehicle["lanes"]]
    return {
        **{k: vehicle[k] for k in POSE},
        "direction": side,
        "section": paths[0][last],
        "held": [
            graph.links[key].id for path in paths for key in path[first : last + 1]
        ],
    }


def probe_vehicle(p, step):
    r = p.rows[step]
    return {
        "slot": r["slot"],
        "id": r["id"],
        "kind": "car",
        "direction": "east",
        "lane": 1,
        "lanes": [1],
        "target": None,
        "x": round(r["distance"], 7),
        "y": 0.0,
        "speed": round(r["speed"], 7),
        "length": 14.0,
        "stopped": r["speed"] == 0,
        "section": r["key"],
        "held": r["held"],
    }


def setup(mode, graph, demand, end):
    return {
        "scenario": SCENARIO,
        "duration": end,
        "steps_per_tick": STEPS,
        "layout": layout(graph),
        "demand": demand,
        "inputs": {
            "version": 1,
            "east_ends": list(EAST_ENDS),
            "west_ends": list(WEST_ENDS),
            "east_release": EAST_RELEASE if mode == "held" else 0,
            "west_release": WEST_RELEASE,
            "truck_target": 3,
            "change_at": CHANGE_AT,
            "capacity": CAPACITY,
        },
    }


def turns(seed, config, samples):
    projector = TurnStream()
    host = {
        "schema": SCHEMA,
        "session_id": new_session_id(),
        "run_id": new_run_id(),
        "seed": seed,
    }
    projector.consume({**host, "event": "run_start", "tick": 0, **config})
    for step, sample in enumerate(samples):
        yield (
            json_bytes(
                projector.consume(
                    {**host, "event": EVENT, "tick": step, "sample": sample}
                )
            )
            + b"\n"
        )


def reference(mode):
    """Reference histories come from #0068, #0065 and #0070, never Rust output."""
    graph = Corridor(SEED)
    east = SpillbackStudy(mode)
    west, _ = drive(SEED, "west", PythonLookup(), WEST_RELEASE)
    probes = [Probe(graph, graph.paths[i], 20 + k, SEED) for k, i in enumerate(EXTRAS)]
    demand = [trip(graph, r, EAST[r["lane"] - 1]) for r in east.setup()["demand"]]
    demand.extend(
        trip(graph, p.request, i) for p, i in zip(probes, EXTRAS, strict=True)
    )
    demand.extend(trip(graph, r, WEST[r["lane"] - 1]) for r in west.requests)
    outcomes = {**east.trial.outcomes, **west.outcomes}
    for p in probes:
        outcomes[p.request["slot"]] = {"travel": p.end + 1, "waiting": 0}
    results = []
    for t in demand:
        out = outcomes[t["slot"]]
        results.append(
            {
                "slot": t["slot"],
                "id": t["id"],
                "destination": t["destination"],
                "travel": out["travel"],
                "exit_step": t["arrival"] + out["travel"] - 1,
                "waiting": out["waiting"],
            }
        )
    end = max(east.trial.end, west.end, *[p.end for p in probes])

    def sample(step):
        f = east.trial.at(step)
        w = west.at(step)
        east_live = step <= east.trial.end
        vehicles = (
            [locate(graph, v, "east") for v in f["vehicles"]] if east_live else []
        )
        events = list(f["events"]) if east_live else []
        for p in probes:
            if step == p.end:
                events.append({"event": "complete", "slot": p.request["slot"]})
            elif step < p.end:
                vehicles.append(probe_vehicle(p, step))
        if step <= west.end:
            vehicles.extend(locate(graph, v, "west") for v in w["vehicles"])
            events.extend(w["events"])
        receiver = (
            east.receiver_samples[step]
            if east_live
            else {
                "free": CAPACITY,
                "used": 0,
                "deck_queue": 0,
                "leader": None,
                "open": True,
                "entered": [],
                "cleared": [],
            }
        )

        def total(k):
            return f["counts"][k] + w["counts"][k]

        completed = total("completed") + sum(p.end <= step for p in probes)
        return {
            "step": step,
            "substep": step % STEPS,
            "vehicles": vehicles,
            "events": events,
            "receiver": receiver,
            "west_open": step >= WEST_RELEASE,
            "counts": {
                "requested": total("requested") + len(probes),
                "active": len(vehicles),
                "completed": completed,
                "offmap": total("offmap"),
                "unfinished": len(demand) - completed,
                "queued": total("queued"),
                "waiting": total("waiting"),
            },
            **({"outcomes": results} if step == end else {}),
        }

    return turns(
        SEED, setup(mode, graph, demand, end), (sample(i) for i in range(end + 1))
    )
