"""Synthetic eastbound crossing, using the accepted lane-lab motion integrator.

Coordinates measure vehicle fronts in map units; this fixture is not calibrated.
"""

from choice_flow import GAP, LANES, STEPS
from choice_flow import Trial as MotionTrial
from diamond_network import STOCK
from sim_identity import creation, entity_id

MERGE_END = 350
DECK_START = 380
DECK_END = 1280
LENGTH = 1500


def demand(seed):
    requests = []
    for slot in range(10):
        arrival = 12 if slot == 0 else 0 if slot == 1 else 150 + slot * 38
        lane = 3 if slot == 0 else 2 if slot == 1 else 1 + slot % 2
        record = creation(
            seed,
            "vehicle",
            slot,
            created_tick=arrival // STEPS,
            created_substep=arrival % STEPS,
            world="east_crossing",
        )
        requests.append(
            {
                "slot": slot,
                **record,
                "kind": "truck" if slot == 1 else "car",
                "arrival": arrival,
                "lane": lane,
                "route": "through",
                "profile": {
                    "patience": 8,
                    "threshold": 12,
                    "cooldown": 45,
                    "mixed": False,
                },
            }
        )
    return requests


class Trial:
    """One drained corridor run with continuous longitudinal coordinates."""

    def __init__(self, seed=42, *, requests=None, movement_limit=None, dispatcher=None):
        self.seed = seed
        network = STOCK.network()
        if not all(
            network.legal((source, "eb_out")) for source in ("eb_main", "eb_on")
        ):
            raise ValueError("Stock eastbound ramp movements must remain legal")
        base = MotionTrial(
            seed,
            requests=demand(seed) if requests is None else requests,
            length=LENGTH,
            rear_exit=True,
            max_steps=2401,
            record_yields=True,
            movement_limit=movement_limit,
            dispatcher=dispatcher,
        )
        self.requests = base.requests
        self.frames = base.frames
        self.outcomes = base.outcomes
        self.end = base.end
        for out in self.outcomes.values():
            out.update(
                entry_step=None, deck_step=None, receive_step=None, exit_step=None
            )
        completed_slots = []
        for frame in self.frames:
            step = frame["step"]
            for row in frame["vehicles"]:
                slot = row["slot"]
                x = row["x"]
                segment = (
                    "approach"
                    if x < DECK_START
                    else "deck"
                    if x < DECK_END
                    else "receiving"
                )
                row["segment"] = segment
                row["segment_id"] = self._id("segment", segment)
                row["lane_id"] = self._id("lane", (segment, row["lane"]))
                row["lane_ids"] = [
                    self._id("lane", (segment, lane)) for lane in row["lanes"]
                ]
                rear = x - row["length"]
                row["segments"] = [
                    name
                    for name, start, end in self._segments()
                    if x >= start and rear < end
                ]
                row["segment_ids"] = [
                    self._id("segment", name) for name in row["segments"]
                ]
                out = self.outcomes[slot]
                for key, reached in (
                    ("entry_step", True),
                    ("deck_step", x >= DECK_START),
                    ("receive_step", x >= DECK_END),
                ):
                    if reached and out[key] is None:
                        out[key] = step
            for event in frame["events"]:
                if event["event"] == "complete":
                    self.outcomes[event["slot"]]["exit_step"] = step
                    completed_slots.append(event["slot"])
            frame["completed_slots"] = sorted(completed_slots)
        self.yield_step = next(
            f["step"]
            for f in self.frames
            if any(e["event"] == "yield" and e["slot"] == 0 for e in f["events"])
        )
        self.merge_step = next(
            f["step"]
            for f in self.frames
            if any(
                r["slot"] == 0 and r["target"] == 2 and 31 < r["y"] < 41
                for r in f["vehicles"]
            )
        )
        self.deck_step = min(
            (
                f
                for f in self.frames
                if {r["slot"] for r in f["vehicles"] if r["segment"] == "deck"}
                >= {0, 1}
            ),
            key=lambda f: abs(
                next(r["x"] for r in f["vehicles"] if r["slot"] == 0)
                - (DECK_START + DECK_END) / 2
            ),
        )["step"]
        self.receive_step = self.outcomes[0]["receive_step"]

    def _id(self, kind, key):
        return entity_id(self.seed, kind, key, world="east_crossing")

    @staticmethod
    def _segments():
        return (
            ("approach", 0, DECK_START),
            ("deck", DECK_START, DECK_END),
            ("receiving", DECK_END, LENGTH),
        )

    def at(self, step):
        return self.frames[min(self.end, max(0, int(step)))]

    def layout(self):
        return layout(self.seed)


def layout(seed):
    """Describe the authored corridor without constructing or running a trial."""
    return {
        "length": LENGTH,
        "merge_end": MERGE_END,
        "deck_start": DECK_START,
        "deck_end": DECK_END,
        "lanes": {str(key): value for key, value in LANES.items()},
        "gap": GAP,
        "segments": [
            {
                "key": name,
                "id": entity_id(seed, "segment", name, world="east_crossing"),
                "created_tick": 0,
                "created_substep": 0,
                "start": start,
                "end": end,
                "lanes": [
                    {
                        "lane": lane,
                        "id": entity_id(
                            seed, "lane", (name, lane), world="east_crossing"
                        ),
                        "created_tick": 0,
                        "created_substep": 0,
                        "y": LANES[lane],
                        "end": MERGE_END if lane == 3 else end,
                    }
                    for lane in ((1, 2, 3) if name == "approach" else (1, 2))
                ],
            }
            for name, start, end in Trial._segments()
        ],
        "connections": [["eb_main", "eb_out"], ["eb_on", "eb_out"]],
        "assumptions": [
            "Synthetic map units and fixed demand; no real-world calibration",
            "Accepted lane-lab acceleration, braking and merge reservations",
            "Completion after rear clears far gate; camera has no engine effect",
        ],
    }
