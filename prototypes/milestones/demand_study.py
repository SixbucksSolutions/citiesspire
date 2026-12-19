"""A fixed regional network with matched trips and movable destinations.

Use only simulation time. Scenario inputs, outcomes and measurements are
shared between the map and headless runs. See README.md for assumptions.
"""

from collections import Counter
from random import Random

import crossing_flow
from crossing_flow import STEPS, TICKS
from crossing_study import Measurement
from sim_identity import creation, entity_id, json_bytes, vehicle_id

CASES = ("base", "jobs", "freight")
PURPOSES = ("commute", "shop", "freight")
NAMES = {"base": "Original sites", "jobs": "Move jobs", "freight": "Move freight"}
LABELS = {
    "commute": "Commutes",
    "shop": "Shopping",
    "freight": "Freight",
    "all": "All trips",
}
# Number per purpose, departure interval [start, end), deadline since request.
WINDOWS = {
    "commute": (32, 0, 18, 100),
    "shop": (20, 20, 42, 105),
    "freight": (20, 9, 33, 110),
}
SITES = (
    ("homes", "Homes"),
    ("shops", "Shops"),
    ("jobs", "Jobs"),
    ("freight", "Freight"),
    ("away", "Away"),
)
VERSION = "citiesspire.trip-demand.v1"


def sites(seed, case):
    if case not in CASES:
        raise ValueError("Unknown site layout")
    return [
        {
            **creation(seed, "site", key, created_tick=0),
            "key": key,
            "name": name,
            "side": "away" if key == "away" else "peninsula",
            "zone": "north" if key in ("shops", case) else "south",
            "moved": key == case,
        }
        for key, name in SITES
    ]


def generate(seed, layout, *, disconnected=()):
    """Locations affect costs only. Site, request and vehicle identities are fixed."""
    rng = Random(seed)
    points = {s["key"]: s for s in layout}
    if points.keys() != dict(SITES).keys() or not set(disconnected) <= points.keys():
        raise ValueError("Unknown or missing site")
    trips = []
    for purpose, (count, start, end, limit) in WINDOWS.items():
        for index in range(count):
            slot = len(trips)
            site = (
                ("jobs" if index % 2 else "homes")
                if purpose == "commute"
                else ("shops" if purpose == "shop" else "freight")
            )
            direction = "out" if site in ("homes", "freight") else "in"
            origin, destination = (
                (site, "away") if direction == "out" else ("away", site)
            )
            step = rng.randrange(start * STEPS, end * STEPS)
            north = points[site]["zone"] == "north"
            # Synthetic connector travel times. Both bridges and their fixed
            # signals are the same across all three site layouts.
            local = {"bay": 17 if north else 3, "gate": 3 if north else 17}
            remote = {"bay": 2, "gate": 2}
            access, egress = (local, remote) if direction == "out" else (remote, local)
            if site in disconnected or "away" in disconnected:
                access, egress = {}, {}
            trips.append(
                {
                    "slot": slot,
                    "id": vehicle_id(seed, slot),
                    "request_id": entity_id(seed, "request", ("regional", slot)),
                    "kind": "truck" if purpose == "freight" else "car",
                    "purpose": purpose,
                    "direction": direction,
                    "origin": points[origin]["side"],
                    "destination": points[destination]["side"],
                    "from_id": points[origin]["id"],
                    "to_id": points[destination]["id"],
                    "arrival": step / STEPS,
                    "due_step": step + limit * STEPS,
                    "access_ticks": access,
                    "egress_ticks": egress,
                }
            )
    return trips


def identity_rows(trips):
    return [
        {k: v for k, v in t.items() if k not in ("access_ticks", "egress_ticks")}
        for t in trips
    ]


def measures(m, frame, ids):
    """Each request belongs to one service state. Late exits are a subset of completions."""
    tick = frame["tick"]
    now = tick * STEPS
    arrivals = [
        m.departures[i]
        for i in ids
        if i in m.departures and m.departures[i]["exit_step"] <= now
    ]
    unserved = sum(i in m.result.unserved for i in ids)
    assigned = Counter(d["route"] for d in arrivals)
    for v in frame["vehicles"]:
        if v["id"] in ids and v["route"] is not None:
            assigned[v["route"]] += 1
    waiting = sum(frame["wait_steps"][i] for i in ids)
    spill = sum(frame["spill_steps"][i] for i in ids)
    finished = len(arrivals)
    return {
        "requested": len(ids),
        "completed": finished,
        "unfinished": len(ids) - finished - unserved,
        "unserved": unserved,
        "missed": sum(d["exit_step"] > m.by_id[d["id"]]["due_step"] for d in arrivals),
        "bay": assigned["bay"],
        "gate": assigned["gate"],
        "unassigned": len(ids) - unserved - sum(assigned.values()),
        "waiting": waiting / STEPS,
        "spillback": spill / STEPS,
        "mean": sum(m.travel[d["id"]] for d in arrivals) / (STEPS * finished)
        if finished
        else None,
    }


class DemandRun:
    def __init__(self, seed, case, *, disconnected=()):
        self.seed = seed
        self.case = case
        self.sites = sites(seed, case)
        trips = generate(seed, self.sites, disconnected=disconnected)
        self.result = crossing_flow.run(seed, "gate", requests=trips, measure=True)
        self.measurement = Measurement("gate", self.result)
        self.lanes = {
            v["id"]: v["lane"]
            for f in self.result.frames
            for v in f["vehicles"]
            if v["stage"] == "bridge"
        }
        self.end = self.measurement.end
        self.by_id = self.measurement.by_id
        self.groups = {
            purpose: tuple(
                t["id"] for t in self.result.requests if t["purpose"] == purpose
            )
            for purpose in PURPOSES
        }
        self.groups["all"] = tuple(self.by_id)
        for f in self.result.frames:
            f["by_purpose"] = {
                key: measures(self.measurement, f, ids)
                for key, ids in self.groups.items()
            }
        self.setup = {
            "scenario": "trip_demand",
            "case": case,
            "duration": self.end,
            "steps_per_tick": STEPS,
            "layout": self.result.layout,
            "demand": self.result.requests,
            "inputs": {
                "version": VERSION,
                "sites": self.sites,
                "windows": WINDOWS,
                "unserved": self.result.unserved,
            },
        }

    def snapshot(self, tick):
        return self.result.frames[min(tick, self.end)]

    def summary(self):
        return {
            "checkpoint": TICKS,
            "at_checkpoint": self.snapshot(TICKS)["by_purpose"],
            "end": self.end,
            "final": self.snapshot(self.end)["by_purpose"],
        }


class Study:
    def __init__(self, seed=42):
        self.seed = seed
        self.runs = {key: DemandRun(seed, key) for key in CASES}
        self.base = self.runs["base"]
        expected = identity_rows(self.base.result.requests)
        for run in self.runs.values():
            if identity_rows(run.result.requests) != expected or json_bytes(
                run.result.layout
            ) != json_bytes(self.base.result.layout):
                raise ValueError("Unmatched demand or network across layouts")

    def summary(self):
        return {
            "seed": self.seed,
            "cases": {key: r.summary() for key, r in self.runs.items()},
        }
