"""Receiving half of the bridge experiment, including both exit signals.

Each direction has one finite receiving link shared by both crossings.
A slot stays occupied through the final exit. A handoff reserves its slot
at the sending barrier, even before the receiving worker sees the packet.
"""

from collections import Counter
from copy import deepcopy

import lane_flow
from crossing_flow import STEPS
from lane_controls import Rules
from roadworks_bridge import DRAIN_LIMIT
from scaling_corridor import HUB
from signal_study import Timing

DIRECTIONS = ("out", "in")


class Landing:
    def __init__(self, seed, capacity):
        self.capacity = capacity
        self.tick = 0
        self.signal = Timing()
        self.active = {}
        self.accepted = set()
        self.incoming = {d: [] for d in DIRECTIONS}
        self.streams = {
            d: lane_flow.iter_frames(
                seed,
                Rules(),
                HUB,
                trips=[],
                incoming=self.incoming[d],
                signal=lambda step, arm: self.signal.permits(1, step, arm),
                ticks=DRAIN_LIMIT,
                tick_snapshots=True,
                measure=True,
            )
            for d in DIRECTIONS
        }
        for stream in self.streams.values():
            next(stream)

    def free(self):
        occupancy = Counter(s["direction"] for s in self.active.values())
        return {d: self.capacity - occupancy[d] for d in DIRECTIONS}

    def advance(self, tick, transfers):
        if tick != self.tick + 1:
            raise ValueError("Nonsequential landing tick")
        start = (tick - 1) * STEPS
        free = self.free()
        fresh = set()
        for v in transfers:
            identity, d = v["id"], v["direction"]
            if (
                d not in free
                or free[d] <= 0
                or identity in self.accepted
                or identity in fresh
                or not max(0, start - STEPS) < v["transfer_step"] <= start
                or v["stage"] != "transfer"
            ):
                raise ValueError("Stale, duplicate or unreserved bridge exit")
            fresh.add(identity)
            free[d] -= 1
        self.accepted.update(fresh)
        self.tick = tick
        events = []
        departures = []
        for v in sorted(transfers, key=lambda s: (s["transfer_step"], s["slot"])):
            s = deepcopy(v)
            # Timed connector travel begins upon crossing the boundary.
            # The worker receives this decision at the next turn barrier.
            s.update(
                stage="egress",
                stopped=False,
                ready_step=s["transfer_step"] + s["egress_ticks"][s["route"]] * STEPS,
            )
            self.active[s["id"]] = s
            events.append(
                {
                    "event": "received",
                    "step": start + 1,
                    "direction": s["direction"],
                    "id": s["id"],
                }
            )
        junctions = []
        for step in range(start + 1, start + STEPS + 1):
            for s in self.active.values():
                if s["stage"] != "egress" or s["ready_step"] > step:
                    continue
                s.update(stage="downstream", stopped=True)
                lane = 1 if s["slot"] % 4 < 2 else 2
                dest = "us101" if lane == 1 else "i280"
                # Same destination assignment and lane engine as #0017.
                self.incoming[s["direction"]].append(
                    dict(
                        s,
                        origin="bridge",
                        destination=dest,
                        route="to_" + dest,
                        direction="south",
                        in_lane=lane,
                        out_lane=lane,
                        _path=("to_" + dest, lane),
                        missed=False,
                        arrival=step / STEPS,
                    )
                )
                events.append(
                    {
                        "event": "exit approach",
                        "step": step,
                        "id": s["id"],
                        "direction": s["direction"],
                    }
                )
            for d in DIRECTIONS:
                node = next(self.streams[d])
                stopped = set(node["stopped_ids"])
                for identity in stopped:
                    self.active[identity]["wait_steps"] += 1
                for detail in node["events"]:
                    events.append(
                        {
                            "event": "exit signal",
                            "step": step,
                            "direction": d,
                            "detail": detail,
                        }
                    )
                for departure in node["departures"]:
                    s = self.active.pop(departure["id"])
                    departures.append(
                        {**s, "stage": "done", "exit_step": step, "stopped": False}
                    )
                    events.append(
                        {
                            "event": "finished",
                            "step": step,
                            "direction": d,
                            "id": s["id"],
                        }
                    )
                if step % STEPS == 0:
                    for s in self.active.values():
                        if s["direction"] == d and s["stage"] == "downstream":
                            s["stopped"] = s["id"] in stopped
                    junctions.append(
                        {
                            "direction": d,
                            "greens": self.signal.greens(1, tick),
                            "pending": node["pending"],
                            "owner": node["owner"],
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
                                for v in node["vehicles"]
                            ],
                        }
                    )
        return {
            "vehicles": [v.copy() for v in self.active.values()],
            "departures": departures,
            "events": events,
            "junctions": junctions,
            "free": self.free(),
        }
