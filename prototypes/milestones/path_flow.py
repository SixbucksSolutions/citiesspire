"""Deterministic finite-link path experiment, with fixed signals.

One lane per link, FIFO following, two-tick exclusive junction crossings and
reserved downstream space. Tick and slot are illustrative units, not calibrated
traffic predictions. Trucks currently share car motion and occupied space.
"""

from collections import Counter
from collections.abc import Callable
from copy import deepcopy
from random import Random
from typing import Any

from path_rules import Network, Path
from sim_identity import vehicle_id


def demand(seed: int) -> list[dict[str, Any]]:
    """Stable matched demand; first two vehicles are return-path probes."""
    rng = Random(seed)
    trips = [
        ("s_in", "s_out"),
        ("n_in", "n_out"),
        ("e_in", "w_out"),
        ("w_in", "e_out"),
        ("s_in", "n_out"),
        ("n_in", "s_out"),
        ("e_in", "s_out"),
        ("w_in", "n_out"),
        ("s_in", "w_out"),
        ("n_in", "e_out"),
    ]
    result = []
    for slot in range(56):
        entry, exit_key = trips[slot] if slot < len(trips) else rng.choice(trips)
        result.append(
            {
                "id": vehicle_id(seed, slot),
                "slot": slot,
                "kind": "truck" if rng.randrange(5) == 0 else "car",
                "arrival": 0 if slot < 2 else (slot - 2) // 3,
                "entry": entry,
                "exit": exit_key,
            }
        )
    return result


class Trial:
    """Run a frozen request set to drain, or a declared 400-tick bound.

    Frames include simulation state after that tick's motion. Waiting counts a
    vehicle at most once per tick, including off-map queue time. Travel includes
    arrival through completion. Spillback counts blocked head-vehicle ticks,
    whereas queued is the current stopped population plus off-map waiters.

    An optional routing_hook(request, entry, exit, history) owns both initial
    routing and replanning. It returns a legal remaining route including entry,
    or None. Without a hook the original bans and marked-probe policy apply.
    """

    median_links = ("ba", "ab")
    detour_links = ("west_loop", "east_loop")

    def __init__(
        self,
        seed: int,
        bans: tuple[Path, ...] = (),
        *,
        network: Network | None = None,
        requests: list[dict[str, Any]] | None = None,
        routing_hook: Callable[[dict[str, Any], str, str, Path], Path | None]
        | None = None,
    ):
        self.network = deepcopy(network) if network is not None else Network()
        self.requests = deepcopy(demand(seed) if requests is None else requests)
        self.frames: list[dict[str, Any]] = []
        self.outcomes: dict[int, dict[str, Any]] = {}
        self._cars: dict[int, dict[str, Any]] = {}
        self._crossings: dict[str, dict[str, Any]] = {}
        self._bans = bans
        self._routing_hook = routing_hook
        for request in self.requests:
            slot = request["slot"]
            if slot in self.outcomes:
                raise ValueError("Request slots must be unique")
            route = self._route(request, request["entry"], ())
            # The marked probes receive the restriction after entering the median.
            initial = (
                self.network.route(request["entry"], request["exit"])
                if slot in (0, 1) and routing_hook is None
                else route
            )
            self.outcomes[slot] = {
                "slot": slot,
                "id": request["id"],
                "entry": request["entry"],
                "exit": request["exit"],
                "path": [],
                "planned": list(initial or ()),
                "status": "unfinished" if route else "unserved",
                "travel": None,
                "wait": 0,
                "detour": False,
                "replan_tick": None,
            }
            self._cars[slot] = {
                "request": request,
                "route": list(initial or ()),
                "index": 0,
                "progress": 0.0,
                "admitted": False,
                "stopped": False,
                "replanned": False,
            }
        for tick in range(401):
            self._step(tick)
            if all(o["status"] != "unfinished" for o in self.outcomes.values()):
                break
        self.end = self.frames[-1]["tick"]

    def _route(self, request: dict[str, Any], entry: str, history: Path) -> Path | None:
        if self._routing_hook is not None:
            return self._routing_hook(request, entry, request["exit"], history)
        return self.network.route(entry, request["exit"], self._bans, history=history)

    def at(self, tick: int) -> dict[str, Any]:
        """Return a clamped frame; callers should treat frames as read-only."""
        return self.frames[max(0, min(tick, self.end))]

    def _link_cars(self, key: str) -> list[int]:
        crossing_slots = {c["slot"] for c in self._crossings.values()}
        return sorted(
            (
                slot
                for slot, car in self._cars.items()
                if car["admitted"]
                and self.outcomes[slot]["status"] == "unfinished"
                and slot not in crossing_slots
                and car["route"][car["index"]] == key
            ),
            key=lambda slot: (-self._cars[slot]["progress"], slot),
        )

    def _room(self, key: str) -> bool:
        link = self.network.links[key]
        occupants = self._link_cars(key)
        reservations = sum(c["next"] == key for c in self._crossings.values())
        return (
            len(occupants) + reservations < link.capacity
            and not reservations
            and all(
                self._cars[slot]["progress"] >= 1 / link.capacity for slot in occupants
            )
        )

    def _step(self, tick: int) -> None:
        events: list[dict[str, Any]] = []
        stopped: set[int] = set()
        spillback = 0
        green = {
            "A": "vertical" if tick % 16 < 8 else "horizontal",
            "B": "vertical" if tick % 16 < 8 else "horizontal",
        }
        # Finish a previously reserved crossing before any new admission.
        arrived: set[int] = set()
        for junction, crossing in sorted(self._crossings.items()):
            if tick - crossing["start"] < 2:
                continue
            slot = crossing["slot"]
            car = self._cars[slot]
            car["index"] += 1
            car["progress"] = 0.0
            key = crossing["next"]
            self.outcomes[slot]["path"].append(key)
            del self._crossings[junction]
            arrived.add(slot)
            if key in self.detour_links:
                self.outcomes[slot]["detour"] = True
            if key in self.median_links and not car["replanned"]:
                car["replanned"] = True
                history = tuple(self.outcomes[slot]["path"][:-1])
                remaining = self._route(car["request"], key, history)
                self.outcomes[slot]["replan_tick"] = tick
                events.append(
                    {
                        "slot": slot,
                        "event": "replan",
                        "history": list(history),
                        "current": key,
                        "plan": list(remaining or ()),
                    }
                )
                if remaining is None:
                    self.outcomes[slot]["status"] = "unserved"
                else:
                    car["route"] = list(history + remaining)
        # FIFO motion; an occupied junction holds its approach queue.
        for key, link in sorted(self.network.links.items()):
            leader = 1.0 + 1 / link.capacity
            for slot in self._link_cars(key):
                car = self._cars[slot]
                if slot in arrived:
                    leader = car["progress"]
                    continue
                before = car["progress"]
                car["progress"] = max(
                    before,
                    min(1.0, before + 1 / link.ticks, leader - 1 / link.capacity),
                )
                route = car["route"]
                if car["progress"] >= 1.0 - 1e-9:
                    car["progress"] = 1.0
                    if car["index"] == len(route) - 1:
                        out = self.outcomes[slot]
                        out["status"] = "completed"
                        out["travel"] = tick - car["request"]["arrival"]
                        events.append({"slot": slot, "event": "complete"})
                        continue
                    next_key = route[car["index"] + 1]
                    junction = link.end
                    phase = "vertical" if key in ("s_in", "n_in") else "horizontal"
                    room = self._room(next_key)
                    if not room:
                        spillback += 1
                    if (
                        junction not in self._crossings
                        and green[junction] == phase
                        and room
                    ):
                        self._crossings[junction] = {
                            "slot": slot,
                            "next": next_key,
                            "start": tick,
                        }
                        events.append(
                            {
                                "slot": slot,
                                "event": "cross",
                                "junction": junction,
                                "next": next_key,
                            }
                        )
                        # At crossing progress zero this vehicle still occupies
                        # the approach endpoint. Retain its following gap for
                        # the remainder of this tick's FIFO update.
                        leader = car["progress"]
                        continue
                if car["progress"] - before < 1e-9:
                    stopped.add(slot)
                leader = car["progress"]
        # Admissions are ordered by demand time then stable slot, independent
        # of request container order and never overwrite a crossing reservation.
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
        for slot in stopped:
            self.outcomes[slot]["wait"] += 1
        vehicles = []
        crossing_by_slot = {c["slot"]: c for c in self._crossings.values()}
        offmap = 0
        for slot, car in sorted(self._cars.items()):
            if self.outcomes[slot]["status"] != "unfinished":
                continue
            if not car["admitted"]:
                offmap += int(car["request"]["arrival"] <= tick)
                continue
            crossing = crossing_by_slot.get(slot)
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
                    "stopped": slot in stopped,
                    "next": car["route"][index + 1]
                    if index + 1 < len(car["route"])
                    else None,
                    "crossing": crossing is not None,
                }
            )
        statuses = Counter(o["status"] for o in self.outcomes.values())
        previous = self.frames[-1]["counts"] if self.frames else {}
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
                    "spillback": previous.get("spillback", 0) + spillback,
                    "detours": sum(o["detour"] for o in self.outcomes.values()),
                    "replans": sum(
                        o["replan_tick"] is not None for o in self.outcomes.values()
                    ),
                    "offmap": offmap,
                },
            }
        )
