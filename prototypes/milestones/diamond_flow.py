"""Illustrative deterministic diamond traffic with finite FIFO storage.

Signals meter surface/ramp arrivals only at A/B. Two tick crossings reserve
downstream space before entry; freeway nodes have no traffic signals.
"""

from collections import Counter
from random import Random
from typing import Any

from diamond_network import MOVEMENTS, Diamond
from sim_identity import vehicle_id


def demand(seed: int) -> list[dict[str, Any]]:
    """Matched requests, including each cardinal movement and stable identities."""
    rng = Random(seed)
    result = []
    for slot in range(60):
        origin, destination = MOVEMENTS[slot] if slot < 12 else rng.choice(MOVEMENTS)
        arrival = 0 if slot < 2 else (slot - 2) // 4
        result.append(
            {
                "id": vehicle_id(seed, slot),
                "slot": slot,
                "arrival": arrival,
                "created_tick": arrival,
                "created_substep": 0,
                "kind": "truck" if rng.randrange(5) == 0 else "car",
                "origin": origin,
                "destination": destination,
            }
        )
    return result


class Trial:
    """Frozen lane choices with bounded drain and complete per-vehicle evidence."""

    def __init__(self, seed: int, design: Diamond):
        self.design = design
        self.network = design.network()
        self.requests = demand(seed)
        self.frames: list[dict[str, Any]] = []
        self.outcomes: dict[int, dict[str, Any]] = {}
        self._cars: dict[int, dict[str, Any]] = {}
        self._crossings: dict[str, dict[str, Any]] = {}
        for request in self.requests:
            slot = request["slot"]
            route = list(design.route(request["origin"], request["destination"]) or ())
            self.outcomes[slot] = {
                "id": request["id"],
                "slot": slot,
                "status": "unfinished" if route else "unserved",
                "planned": route,
                "path": [],
                "wait": 0,
                "travel": None,
                "detour": "next_exit" in route,
                "stops": 0,
                "spillback": 0,
            }
            self._cars[slot] = {
                "request": request,
                "route": route,
                "index": 0,
                "progress": 0.0,
                "admitted": False,
                "stopped": False,
            }
        for tick in range(1001):
            self._step(tick)
            if all(o["status"] != "unfinished" for o in self.outcomes.values()):
                break
        self.end = self.frames[-1]["tick"]

    def at(self, tick: int) -> dict[str, Any]:
        return self.frames[max(0, min(tick, self.end))]

    def _occupants(self, key: str) -> list[int]:
        crossing = {c["slot"] for c in self._crossings.values()}
        return sorted(
            (
                s
                for s, c in self._cars.items()
                if c["admitted"]
                and self.outcomes[s]["status"] == "unfinished"
                and s not in crossing
                and c["route"][c["index"]] == key
            ),
            key=lambda s: (-self._cars[s]["progress"], s),
        )

    def _room(self, key: str) -> bool:
        link = self.network.links[key]
        occupants = self._occupants(key)
        reserved = sum(c["next"] == key for c in self._crossings.values())
        return (
            len(occupants) + reserved < link.capacity
            and not reserved
            and all(self._cars[s]["progress"] >= 1 / link.capacity for s in occupants)
        )

    def _step(self, tick: int) -> None:
        green = {
            "A": "surface" if tick % 20 < 10 else "ramp",
            "B": "surface" if (tick + 5) % 20 < 10 else "ramp",
        }
        events = []
        stopped: set[int] = set()
        arrived: set[int] = set()
        for node, crossing in sorted(self._crossings.items()):
            if tick - crossing["start"] < 2:
                continue
            slot = crossing["slot"]
            car = self._cars[slot]
            car["index"] += 1
            car["progress"] = 0.0
            self.outcomes[slot]["path"].append(crossing["next"])
            arrived.add(slot)
            del self._crossings[node]
        for key, link in sorted(self.network.links.items()):
            leader = 1.0 + 1 / link.capacity
            for slot in self._occupants(key):
                car = self._cars[slot]
                if slot in arrived:
                    leader = car["progress"]
                    continue
                before = car["progress"]
                car["progress"] = max(
                    before,
                    min(1.0, before + 1 / link.ticks, leader - 1 / link.capacity),
                )
                if car["progress"] >= 1 - 1e-9:
                    car["progress"] = 1.0
                    out = self.outcomes[slot]
                    if car["index"] == len(car["route"]) - 1:
                        out["status"] = "completed"
                        out["travel"] = tick - car["request"]["arrival"]
                        events.append({"slot": slot, "event": "complete"})
                        continue
                    next_key = car["route"][car["index"] + 1]
                    room = self._room(next_key)
                    if not room:
                        out["spillback"] += 1
                    phase = "ramp" if key in ("eb_off", "wb_off") else "surface"
                    allowed = link.end not in green or green[link.end] == phase
                    if link.end not in self._crossings and allowed and room:
                        self._crossings[link.end] = {
                            "slot": slot,
                            "next": next_key,
                            "start": tick,
                        }
                        events.append(
                            {
                                "slot": slot,
                                "event": "cross",
                                "junction": link.end,
                                "next": next_key,
                            }
                        )
                        leader = car["progress"]
                        continue
                if car["progress"] - before < 1e-9:
                    stopped.add(slot)
                leader = car["progress"]
        for slot, car in sorted(
            self._cars.items(),
            key=lambda item: (item[1]["request"]["arrival"], item[0]),
        ):
            if (
                car["admitted"]
                or self.outcomes[slot]["status"] != "unfinished"
                or car["request"]["arrival"] > tick
            ):
                continue
            key = car["route"][0]
            if self._room(key):
                car["admitted"] = True
                self.outcomes[slot]["path"].append(key)
                events.append({"slot": slot, "event": "enter", "link": key})
            else:
                stopped.add(slot)
        vehicles = []
        crossing_slots = {c["slot"]: c for c in self._crossings.values()}
        offmap = 0
        for slot, car in sorted(self._cars.items()):
            if slot in stopped:
                self.outcomes[slot]["wait"] += 1
                if not car["stopped"]:
                    self.outcomes[slot]["stops"] += 1
            car["stopped"] = slot in stopped
            if self.outcomes[slot]["status"] != "unfinished":
                continue
            if not car["admitted"]:
                offmap += int(car["request"]["arrival"] <= tick)
                continue
            crossing = crossing_slots.get(slot)
            index = car["index"]
            vehicles.append(
                {
                    "id": car["request"]["id"],
                    "slot": slot,
                    "kind": car["request"]["kind"],
                    "link": car["route"][index],
                    "progress": (tick - crossing["start"]) / 2
                    if crossing
                    else car["progress"],
                    "crossing": crossing is not None,
                    "stopped": slot in stopped,
                    "next": car["route"][index + 1]
                    if index + 1 < len(car["route"])
                    else None,
                }
            )
        statuses = Counter(o["status"] for o in self.outcomes.values())
        self.frames.append(
            {
                "tick": tick,
                "vehicles": vehicles,
                "events": events,
                "green": green,
                "counts": {
                    "requested": len(self.requests),
                    "completed": statuses["completed"],
                    "unfinished": statuses["unfinished"],
                    "unserved": statuses["unserved"],
                    "waiting": sum(o["wait"] for o in self.outcomes.values()),
                    "queued": len(stopped),
                    "spillback": sum(o["spillback"] for o in self.outcomes.values()),
                    "offmap": offmap,
                    "detours": sum(o["detour"] for o in self.outcomes.values()),
                },
            }
        )
