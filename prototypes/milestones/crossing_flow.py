"""Matched crossing experiment with lane service and connected signal exits.

Bridge lanes have independent FIFO entry headways and finite deck residence.
After the deck, the accepted lane engine supplies physical car following,
conflict reservation and fixed Timing signals. No case changes signal capacity.
"""

from dataclasses import dataclass
from random import Random

import first_flow
import lane_flow
from lane_controls import Rules
from signal_study import Timing
from sim_identity import creation
from turn import vehicle_id

STEPS = first_flow.STEPS
TICKS = 90
MAX_TICKS = 600
HEADWAY = {"car": 7.2, "truck": 9.6}
DECK_TIME = {"bay": 12, "gate": 16}


@dataclass
class Result:
    requests: list
    frames: list
    layout: dict
    unserved: list


def demand(seed):
    """Balanced, seeded two-way demand independent of the road case."""
    rng = Random(seed)
    return [
        {
            "id": vehicle_id(seed, slot),
            "slot": slot,
            "arrival": round((slot // 2) * 0.55 * STEPS) / STEPS,
            "kind": "truck" if rng.random() < 0.24 else "car",
            "direction": "out" if slot % 2 == 0 else "in",
            "origin": "peninsula" if slot % 2 == 0 else "away",
            "destination": "away" if slot % 2 == 0 else "peninsula",
            "access_zone": rng.randrange(3),
        }
        for slot in range(64)
    ]


def run(seed, case, *, requests=None, outage=False):
    """Collect initial/checkpoint/drained frames; outage disconnects all paths.

    Departures are per-tick events, exit_step is absolute. Route choices are
    made once, from free travel time plus observed pre-crossing queues. Deck
    residence is explicitly timed; downstream has no fictitious output bonus.
    """
    if case not in ("base", "wide", "gate"):
        raise ValueError("Unknown crossing case")
    trips = [dict(t) for t in (demand(seed) if requests is None else requests)]
    if len({t["id"] for t in trips}) != len(trips) or len(
        {t["slot"] for t in trips}
    ) != len(trips):
        raise ValueError("Request identities and slots must be unique")
    for t in trips:
        t["created_tick"] = int(t["arrival"])
        t["created_substep"] = round(t["arrival"] * STEPS) % STEPS
        if (
            t["kind"] not in HEADWAY
            or t["direction"] not in ("in", "out")
            or not 0 <= t["arrival"] < TICKS
        ):
            raise ValueError("Invalid request")
    timing = Timing()
    lanes = {"bay": 3 if case == "wide" else 2}
    if case == "gate":
        lanes["gate"] = 2
    layout = {
        "case": case,
        "lanes_per_direction": lanes,
        "deck_time": DECK_TIME,
        "headway": HEADWAY,
        "signal_plan": timing.snapshot(),
        "checkpoint": TICKS,
        "outage": outage,
        "downstream": "shared connected lane junction per direction",
    }
    layout["nodes"] = [
        dict(
            creation(seed, "junction", ("crossing", d, n), created_tick=0),
            direction=d,
            position=n,
        )
        for d in ("out", "in")
        for n in ("upstream", "downstream")
    ]
    layout["segments"] = [
        dict(
            creation(seed, "road_segment", ("crossing", r, d, lane), created_tick=0),
            route=r,
            direction=d,
            lane=lane,
        )
        for r, count in lanes.items()
        for d in ("out", "in")
        for lane in range(1, count + 1)
    ]
    states = {
        t["id"]: dict(
            t, route=None, stage="approach", lane=None, progress=0.0, stopped=False
        )
        for t in trips
    }
    queues = {
        (d, r, lane): []
        for d in ("out", "in")
        for r, count in lanes.items()
        for lane in range(1, count + 1)
    }
    next_entry = dict.fromkeys(queues, 0)
    deck = {}
    done = set()
    incoming = {d: [] for d in ("out", "in")}
    streams = {
        d: lane_flow.iter_frames(
            seed,
            Rules(),
            (616, 424),
            trips=[],
            incoming=incoming[d],
            blocked=False,
            signal=lambda step, origin: timing.permits(1, step, origin),
            ticks=MAX_TICKS,
            tick_snapshots=True,
        )
        for d in incoming
    }
    samples = {d: next(stream) for d, stream in streams.items()}
    upstream_ready = {t["id"] for t in trips if t["slot"] % 3 != 0}
    upstream = {}
    feeders = {}
    for direction in incoming:
        source = []
        for t in trips:
            if not outage and t["direction"] == direction and t["slot"] % 3 == 0:
                arm = "us101" if t["slot"] % 2 == 0 else "i280"
                source.append(
                    dict(
                        t,
                        origin=arm,
                        destination="bridge",
                        route=arm,
                        direction="north",
                    )
                )
        upstream[direction] = lane_flow.iter_frames(
            seed,
            Rules(),
            (616, 424),
            trips=source,
            blocked=False,
            signal=lambda step, origin: timing.permits(0, step, origin),
            ticks=MAX_TICKS,
            tick_snapshots=True,
        )
        feeders[direction] = next(upstream[direction])
    layout["upstream_share"] = "slots divisible by 3; others are local entrance demand"
    frames = []
    events, departures = [], []

    def event(step, action, state):
        events.append(
            {
                "step": step,
                "event": action,
                "id": state["id"],
                "route": state["route"],
                "direction": state["direction"],
                "lane": state["lane"],
            }
        )

    def capture(tick):
        # Keep lane-engine observations, including positions that do not
        # fit the smaller bridge diagram. IDs join these back to requests.
        junctions = []
        for node in layout["nodes"]:
            upstream_node = node["position"] == "upstream"
            scene = (feeders if upstream_node else samples)[node["direction"]]
            junctions.append(
                {
                    "id": node["id"],
                    "greens": timing.greens(0 if upstream_node else 1, tick),
                    "owner": scene["owner"],
                    "pending": scene["pending"],
                    "vehicles": [
                        {
                            k: v[k]
                            for k in (
                                "id",
                                "slot",
                                "front",
                                "rear",
                                "speed",
                                "lane",
                                "route",
                                "reserved",
                            )
                        }
                        for v in scene["vehicles"]
                    ],
                }
            )
        return {
            "tick": tick,
            "junctions": junctions,
            "vehicles": [
                dict(s)
                for s in states.values()
                if s["arrival"] <= tick and s["id"] not in done and not outage
            ],
            "departures": list(departures),
            "events": list(events),
            "completed": len(done),
            "requested": len(trips),
        }

    frames.append(capture(0))
    for step in range(1, MAX_TICKS * STEPS + 1):
        now = step / STEPS
        for s in states.values():
            if s["arrival"] > now or s["id"] in done:
                continue
            if s["route"] is None and not outage and s["id"] in upstream_ready:
                zone = s.get("access_zone", 1)
                costs = {}
                for route, count in lanes.items():
                    access = 3 + zone * 2 if route == "bay" else 11 - zone * 2
                    backlog = sum(
                        len(queues[(s["direction"], route, n)])
                        for n in range(1, count + 1)
                    )
                    costs[route] = access + DECK_TIME[route] + backlog * 7.8 / count
                route = min(costs, key=lambda r: (costs[r], r))
                key = min(
                    (k for k in queues if k[:2] == (s["direction"], route)),
                    key=lambda k: (len(queues[k]), next_entry[k], k[2]),
                )
                s.update(
                    route=route,
                    stopped=False,
                    lane=key[2],
                    ready_step=step
                    + round(
                        (3 + zone * 2 if route == "bay" else 11 - zone * 2) * STEPS
                    ),
                )
                queues[key].append(s["id"])
                event(step, "route chosen", s)
                events[-1]["estimated_ticks_to_far_shore"] = costs
            if s["stage"] == "approach" and s.get("ready_step", float("inf")) <= step:
                s.update(stage="waiting", stopped=True)
            if outage:
                s["stopped"] = True
        for key, queue in queues.items():
            queue.sort(
                key=lambda identity: (
                    states[identity]["ready_step"],
                    states[identity]["slot"],
                )
            )
            if queue and step >= next_entry[key]:
                s = states[queue[0]]
                if s["stage"] == "waiting":
                    queue.pop(0)
                    transit = DECK_TIME[key[1]]
                    deck[s["id"]] = (step, step + round(transit * STEPS))
                    next_entry[key] = step + round(HEADWAY[s["kind"]] * STEPS)
                    s.update(stage="bridge", stopped=False)
                    event(step, "deck entered", s)
        for identity, (entry, exit_step) in list(deck.items()):
            s = states[identity]
            s["progress"] = min(1.0, (step - entry) / (exit_step - entry))
            if step >= exit_step:
                del deck[identity]
                s.update(stage="downstream", stopped=True)
                destination = "us101" if s["slot"] % 4 < 2 else "i280"
                incoming[s["direction"]].append(
                    dict(
                        s,
                        origin="bridge",
                        destination=destination,
                        route="to_" + destination,
                        direction="south",
                        in_lane=1 if destination == "us101" else 2,
                        out_lane=1 if destination == "us101" else 2,
                        _path=("to_" + destination, 1 if destination == "us101" else 2),
                        missed=False,
                        arrival=now,
                    )
                )
                event(step, "deck cleared", s)
        for direction, source_stream in upstream.items():
            source_sample = next(source_stream)
            feeders[direction] = source_sample
            for departure in source_sample["departures"]:
                upstream_ready.add(departure["id"])
                event(step, "upstream cleared", states[departure["id"]])
            if step % STEPS == 0:
                source_bodies = {v["id"]: v for v in source_sample["vehicles"]}
                for s in states.values():
                    if s["direction"] == direction and s["id"] not in upstream_ready:
                        s["stopped"] = (
                            s["id"] not in source_bodies
                            or source_bodies[s["id"]]["speed"] == 0
                        )
            for detail in source_sample["events"]:
                events.append(
                    {
                        "step": step,
                        "event": "upstream junction",
                        "direction": direction,
                        "detail": detail,
                    }
                )
        for direction, stream in streams.items():
            sample = next(stream)
            samples[direction] = sample
            if step % STEPS == 0:
                moving = {v["id"]: v for v in sample["vehicles"]}
                for s in states.values():
                    if s["direction"] == direction and s["stage"] == "downstream":
                        s["stopped"] = (
                            s["id"] not in moving or moving[s["id"]]["speed"] == 0
                        )
            for departure in sample["departures"]:
                s = states[departure["id"]]
                done.add(s["id"])
                departures.append(
                    {
                        "id": s["id"],
                        "slot": s["slot"],
                        "exit_step": step,
                        "route": s["route"],
                        "direction": direction,
                    }
                )
                event(step, "trip completed", s)
            for detail in sample["events"]:
                events.append(
                    {
                        "step": step,
                        "event": "junction",
                        "direction": direction,
                        "detail": detail,
                    }
                )
        if step % STEPS == 0:
            frames.append(capture(step // STEPS))
            events.clear()
            departures.clear()
            if step >= TICKS * STEPS and (len(done) == len(trips) or outage):
                break
    if not outage and len(done) != len(trips):
        raise RuntimeError("Drain horizon exhausted; unfinished trips are not unserved")
    return Result(trips, frames, layout, [t["id"] for t in trips] if outage else [])
