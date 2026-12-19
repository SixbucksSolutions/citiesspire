"""Finite two-way bridge storage with receiving-junction credits."""

from typing import cast

import crossing_flow
import lane_flow
from lane_controls import Rules
from signal_study import Timing

STEPS = crossing_flow.STEPS
DECK_TIME = crossing_flow.DECK_TIME
HEADWAY = crossing_flow.HEADWAY
# Short synthetic decks make the queue tail observable. Spacing is
# expressed in deck lengths and includes the required following gap.
SPACE = {"car": 0.25, "truck": 0.375}
# A one-place receiving link can serialize an entire peak, including
# repeated red lights. Bound drain independently of the #0013 horizon.
DRAIN_LIMIT = 3600
ACCESS_LIMIT = 5
CLOSE = 18
REOPEN = 62


class BridgeState(crossing_flow.CrossingState):
    """Finite-storage bridge adds a cumulative wait counter to each trip."""

    wait_steps: int


class Bridge:
    def __init__(self, seed, requests, works):
        self.works = works
        self.tick = 0
        self.blocked_steps = 0
        self.states: dict[str, BridgeState] = {
            t["id"]: cast(
                BridgeState,
                dict(
                    t,
                    stage="approach",
                    route=None,
                    lane=None,
                    progress=0.0,
                    stopped=False,
                    wait_steps=0,
                ),
            )
            for t in requests
        }
        if len(self.states) != len(requests):
            raise ValueError("Duplicate requests")
        self.done = set()
        self.reservations = {d: set() for d in ("out", "in")}
        self.denied = set()
        self.denied_steps = 0
        self.full_steps = 0
        self.ready = {t["id"] for t in requests if t["slot"] % 3}
        self.keys = [
            (d, r, n) for d in ("out", "in") for r in ("bay", "gate") for n in (1, 2)
        ]
        self.deck = {k: [] for k in self.keys}
        self.next_entry = dict.fromkeys(self.keys, 0)
        self.timing = Timing()
        self.sources = {}
        for direction in ("out", "in"):
            trips = []
            for t in requests:
                if t["direction"] == direction and t["slot"] % 3 == 0:
                    arm = "us101" if t["slot"] % 2 == 0 else "i280"
                    trips.append(
                        dict(
                            t,
                            origin=arm,
                            destination="bridge",
                            route=arm,
                            direction="north",
                        )
                    )
            stream = lane_flow.iter_frames(
                seed,
                Rules(),
                (616, 424),
                trips=trips,
                blocked=False,
                signal=lambda step, origin: self.timing.permits(0, step, origin),
                reserve_exit=self._reserve,
                ticks=DRAIN_LIMIT,
                tick_snapshots=True,
                measure=True,
            )
            next(stream)
            self.sources[direction] = stream

    def _reserve(self, step, trip):
        """Hold one approach place from green entry until deck admission."""
        identity = trip["id"]
        occupied = self.reservations[self.states[identity]["direction"]]
        if identity in occupied:
            return True
        if len(occupied) >= ACCESS_LIMIT:
            self.denied.add(identity)
            self.denied_steps += 1
            return False
        occupied.add(identity)
        return True

    def closed(self, key, step):
        return (
            self.works
            and key == ("out", "bay", 2)
            and CLOSE * STEPS <= step < REOPEN * STEPS
        )

    def _choose(self, s, step):
        keys = [
            k
            for k in self.keys
            if k[0] == s["direction"]
            and k[1] in s["access_ticks"]
            and not self.closed(k, step)
        ]
        costs = {}
        for k in keys:
            route = k[1]
            count = sum(other[1] == route for other in keys)
            backlog = sum(
                v["route"] == route
                and v["direction"] == s["direction"]
                and v["stage"] in ("access", "waiting", "bridge")
                for v in self.states.values()
                if v["id"] not in self.done and v["id"] != s["id"]
            )
            costs[route] = (
                s["access_ticks"][route]
                + DECK_TIME[route]
                + s.get("egress_ticks", {}).get(route, 0)
                + backlog * 7.8 / count
            )
        route = min(costs, key=lambda r: (costs[r], r))
        key = min(
            (k for k in keys if k[1] == route),
            key=lambda k: (
                sum(
                    v["route"] == route
                    and v["lane"] == k[2]
                    and v["direction"] == k[0]
                    and v["id"] not in self.done
                    for v in self.states.values()
                ),
                self.next_entry[k],
                k[2],
            ),
        )
        return key, costs

    def advance(self, tick, credits):
        """Advance one tick; shared direction credits bound deck transfers."""
        if tick != self.tick + 1:
            raise ValueError("Ticks must be consecutive from 1")
        if set(credits) != {"out", "in"} or any(
            type(v) is not int or v < 0 for v in credits.values()
        ):
            raise ValueError("Invalid receiving credits")
        available = dict(credits)
        transfers, events = [], []
        blocked_now = 0
        junctions = []
        deck_samples = []
        self.denied.clear()

        def event(step, action, state=None, **details):
            events.append(
                dict(
                    step=step,
                    event=action,
                    id=None if state is None else state["id"],
                    route=None if state is None else state["route"],
                    **details,
                )
            )

        for step in range(self.tick * STEPS + 1, tick * STEPS + 1):
            if self.works and step in (CLOSE * STEPS, REOPEN * STEPS):
                event(
                    step,
                    "lane closed" if step == CLOSE * STEPS else "lane reopened",
                    direction="out",
                    lane=2,
                    affected_route="bay",
                )
            for direction, stream in self.sources.items():
                sample = next(stream)
                for departure in sample["departures"]:
                    self.ready.add(departure["id"])
                    event(step, "upstream cleared", self.states[departure["id"]])
                stopped = set(sample["stopped_ids"])
                for s in self.states.values():
                    if s["direction"] == direction and s["id"] not in self.ready:
                        s["stopped"] = s["id"] in stopped
                for detail in sample["events"]:
                    events.append(
                        {
                            "event": "entry signal",
                            "step": step,
                            "direction": direction,
                            "detail": detail,
                        }
                    )
                if step % STEPS == 0:
                    junctions.append(
                        {
                            "direction": direction,
                            "greens": self.timing.greens(0, tick),
                            "owner": sample["owner"],
                            "pending": sample["pending"],
                            "bodies": [
                                {
                                    k: v[k]
                                    for k in (
                                        "id",
                                        "lane",
                                        "front",
                                        "rear",
                                        "speed",
                                        "route",
                                        "reserved",
                                    )
                                }
                                for v in sample["vehicles"]
                            ],
                        }
                    )
            for s in self.states.values():
                if s["id"] in self.done or s["arrival"] * STEPS > step:
                    continue
                if s["route"] is None and s["id"] in self.ready:
                    places = self.reservations[s["direction"]]
                    if s["id"] not in places and len(places) >= ACCESS_LIMIT:
                        s["stopped"] = True
                        continue
                    places.add(s["id"])
                    key, costs = self._choose(s, step)
                    assert "access_ticks" in s
                    s.update(
                        route=key[1],
                        lane=key[2],
                        stage="access",
                        stopped=False,
                        ready_step=step + s["access_ticks"][key[1]] * STEPS,
                    )
                    event(step, "route chosen", s, costs=costs, lane=s["lane"])
                elif s["stage"] in ("access", "waiting") and self.closed(
                    (s["direction"], s["route"], s["lane"]), step
                ):
                    old = s["route"]
                    key, costs = self._choose(s, step)
                    # Alternative connector travel is additional, never teleported.
                    if key[1] != old:
                        assert "ready_step" in s and "access_ticks" in s
                        s["ready_step"] = (
                            max(step, s["ready_step"])
                            + s["access_ticks"][key[1]] * STEPS
                        )
                        s["stage"] = "access"
                    s.update(route=key[1], lane=key[2], stopped=s["stage"] == "waiting")
                    event(
                        step,
                        "rerouted" if old != key[1] else "merged",
                        s,
                        from_route=old,
                        costs=costs,
                        lane=s["lane"],
                    )
                if s["stage"] == "access":
                    assert "ready_step" in s
                    if s["ready_step"] <= step:
                        s.update(stage="waiting", stopped=True)
            blocked_now = 0

            # Give the first available space to the longest-held lane head.
            def priority(key, current_step=step):
                lane = self.deck[key]
                head = self.states[lane[0]] if lane else {}
                return (
                    head.get("held_since", current_step),
                    head.get("slot", len(self.states)),
                    key,
                )

            for key in sorted(self.deck, key=priority):
                deck = self.deck[key]
                pressure = False
                leader = None
                for identity in list(deck):
                    s = self.states[identity]
                    previous = s["progress"]
                    target = min(1.0, previous + 1 / (DECK_TIME[key[1]] * STEPS))
                    if leader is not None:
                        target = min(
                            target,
                            max(previous, leader["progress"] - SPACE[leader["kind"]]),
                        )
                    s["progress"] = target
                    if leader is None and target >= 1 - 1e-12:
                        if available[key[0]]:
                            available[key[0]] -= 1
                            s.update(
                                stage="transfer",
                                progress=1.0,
                                stopped=False,
                                transfer_step=step,
                            )
                            transfers.append(dict(s))
                            self.done.add(identity)
                            deck.remove(identity)
                            event(
                                step,
                                "deck cleared",
                                s,
                                direction=s["direction"],
                                lane=s["lane"],
                            )
                            continue
                        pressure = True
                        s.setdefault("held_since", step)
                    s["stopped"] = target <= previous + 1e-12
                    if pressure and s["stopped"]:
                        blocked_now += 1
                        self.blocked_steps += 1
                    leader = s
                waiting = sorted(
                    (
                        s
                        for s in self.states.values()
                        if s["id"] not in self.done
                        and s["stage"] == "waiting"
                        and (s["direction"], s["route"], s["lane"]) == key
                    ),
                    key=crossing_flow.ready_order,
                )
                if (
                    waiting
                    and not self.closed(key, step)
                    and step >= self.next_entry[key]
                ):
                    tail = self.states[deck[-1]] if deck else None
                    if tail is None or tail["progress"] >= SPACE[tail["kind"]]:
                        s = waiting[0]
                        s.update(stage="bridge", progress=0.0, stopped=False)
                        self.reservations[s["direction"]].remove(s["id"])
                        deck.append(s["id"])
                        self.next_entry[key] = step + round(HEADWAY[s["kind"]] * STEPS)
                        event(
                            step,
                            "deck entered",
                            s,
                            lane=s["lane"],
                            direction=s["direction"],
                        )
                    elif pressure:
                        self.full_steps += 1
            deck_samples.append(
                [
                    [v["slot"], v["route"], v["lane"], v["progress"], v["stopped"]]
                    for v in self.states.values()
                    if v["stage"] == "bridge"
                ]
            )
            for s in self.states.values():
                if (
                    s["id"] not in self.done
                    and s["arrival"] * STEPS <= step
                    and s["stopped"]
                ):
                    s["wait_steps"] += 1
        self.tick = tick
        return {
            "vehicles": [
                dict(s)
                for s in self.states.values()
                if s["id"] not in self.done and s["arrival"] <= tick
            ],
            "transfers": transfers,
            "events": events,
            "blocked_steps": self.blocked_steps,
            "blocked_now": blocked_now,
            "junctions": junctions,
            "deck_samples": deck_samples,
            "access_used": {d: len(v) for d, v in self.reservations.items()},
            "held_at_green": sorted(self.denied),
            "held_steps": self.denied_steps,
            "full_steps": self.full_steps,
        }
