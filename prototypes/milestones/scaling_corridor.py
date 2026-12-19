"""Stepwise connected junction pairs with a turn-boundary admission queue.

A vehicle joins the link only after its rear clears A's exit. It is eligible
at B's upstream boundary on the next tick, with its identity unchanged.
The queue has no physical length or upstream backpressure.
"""

import first_flow
import lane_flow
from lane_controls import Rules
from sim_identity import creation

TICKS = first_flow.TICKS
STEPS = first_flow.STEPS
HUB = (616, 424)
VARIANTS = ("open", "full_exit", "late", "late_connected")


class Corridor:
    """Persistent pair; advance commits exactly twelve physical substeps."""

    def __init__(self, seed, index, *, signal=None, background_count=16):
        if signal is not None and not 0 <= background_count <= 16:
            raise ValueError("background_count must be between 0 and 16")
        self.index = index
        self.tick = 0
        self.transfers = 0
        self.completed = 0
        self.link = []
        self.incoming = []
        self.variant = VARIANTS[index % len(VARIANTS)]
        self.nodes = [
            creation(seed, "junction", ("scaling", index, n), created_tick=0)
            for n in range(2)
        ]
        rules = Rules()
        if self.variant == "late_connected":
            rules = rules.connect("to_i280", 1, 1)
        pair_seed = seed + index * 1009
        source = lane_flow.demand(pair_seed)
        background = lane_flow.demand(pair_seed + 100000)[:2]
        if signal is not None:
            background = [
                t
                for t in lane_flow.demand(pair_seed + 100000)
                if t["origin"] != "bridge"
            ][:background_count]
        self.requests = [
            [dict(trip) for trip in group] for group in (source, background)
        ]
        for trip in source + background:
            trip["created_tick"] = trip["arrival"]
            trip["created_substep"] = 0
        self.requested = len(source) + len(background)
        self.source = {t["id"]: t for t in source}
        self.streams = [
            lane_flow.iter_frames(
                pair_seed,
                rules,
                HUB,
                trips=source,
                late=self.variant.startswith("late"),
                blocked=self.variant == "full_exit",
                signal=None
                if signal is None
                else lambda step, origin: signal(0, step, origin),
            ),
            lane_flow.iter_frames(
                pair_seed + 100000,
                Rules(),
                HUB,
                trips=background,
                incoming=self.incoming,
                signal=None
                if signal is None
                else lambda step, origin: signal(1, step, origin),
            ),
        ]
        self.frames = [next(stream) for stream in self.streams]

    def _transfer(self, identity):
        old = self.source[identity]
        route = "to_us101" if old["slot"] % 2 == 0 else "to_i280"
        lane = 1 if route == "to_us101" else 2
        trip = {key: value for key, value in old.items() if not key.startswith("_")}
        trip.update(
            origin="bridge",
            destination=route[3:],
            route=route,
            requested_route=route,
            requested_destination=route[3:],
            direction="south",
            arrival=self.tick,
            in_lane=lane,
            out_lane=lane,
            _path=(route, lane),
            missed=False,
        )
        # A slots and B background slots must remain unique inside B.
        trip["slot"] = old["slot"] + 100
        trip.pop("change_from", None)
        self.link.append(trip)
        self.transfers += 1

    def advance(self, observe=None):
        if self.tick >= TICKS:
            raise StopIteration("Corridor run finished")
        self.incoming.extend(self.link)
        self.link.clear()
        self.tick += 1
        events = []
        movement = []
        for substep in range(STEPS):
            sample = []
            for junction, stream in enumerate(self.streams):
                previous = {v["id"] for v in self.frames[junction]["vehicles"]}
                frame = next(stream)
                self.frames[junction] = frame
                # Keep intermediate movement observable even if two paths
                # converge again before the turn ends. Slots are local to
                # each junction. Admission and handoff events retain UUIDs.
                sample.append(
                    [
                        frame["owner"],
                        frame["queued"],
                        [
                            [
                                v["slot"],
                                v["front"],
                                v["speed"],
                                v["lane"],
                                v["route"],
                                v["in_lane"],
                                v["out_lane"],
                                v["changing"],
                            ]
                            for v in frame["vehicles"]
                        ],
                    ]
                )
                events.extend(
                    {"junction": junction, "substep": substep + 1, "event": event}
                    for event in frame["events"]
                )
                for vehicle in frame["vehicles"]:
                    if vehicle["id"] not in previous:
                        events.append(
                            {
                                "junction": junction,
                                "substep": substep + 1,
                                "event": "admitted",
                                "id": vehicle["id"],
                                "slot": vehicle["slot"],
                            }
                        )
                for departure in frame["departures"]:
                    events.append(
                        {
                            "junction": junction,
                            "substep": substep + 1,
                            "event": "departed",
                            "id": departure["id"],
                        }
                    )
                    if (
                        junction == 0
                        and self.source[departure["id"]]["destination"] == "bridge"
                    ):
                        self._transfer(departure["id"])
                        events.append(
                            {
                                "junction": junction,
                                "substep": substep + 1,
                                "event": "transfer queued",
                                "id": departure["id"],
                            }
                        )
                    else:
                        self.completed += 1
            if observe is not None:
                observe(
                    (self.tick - 1) * STEPS + substep + 1,
                    self.frames[0],
                    self.frames[1],
                    self.link,
                )
            movement.append(sample)
        junctions = [
            dict(frame, active=len(frame["vehicles"]), **node)
            for frame, node in zip(self.frames, self.nodes, strict=True)
        ]
        return {
            "tick": self.tick,
            "index": self.index,
            "variant": self.variant,
            "active": sum(j["active"] for j in junctions),
            "queued": sum(j["queued"] for j in junctions) + len(self.link),
            "requested": self.requested,
            "completed": self.completed,
            "successful": self.completed
            - sum(f["completed"] - f["successful"] for f in self.frames),
            "transfers": self.transfers,
            "link_queued": len(self.link),
            "link": [{"id": t["id"], "kind": t["kind"]} for t in self.link],
            "events": events,
            "substeps": movement,
            "junctions": junctions,
        }
