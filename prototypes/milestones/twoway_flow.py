"""Two isolated carriageways on one clock and one synthetic bridge alignment.

Deck IDs, diagram slots and estimated ramp attachments come from #0064.
Distances follow the uncalibrated #0061 corridor. Freight and lane choices
are test inputs, with no inference about actual truck access or capacity.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from heapq import merge

import shore_inventory
from choice_flow import LANE_SPACING, STEPS, Trial
from east_flow import DECK_END, DECK_START, LENGTH
from native_study import RecordingLookup
from sim_identity import creation

WORLD = "two-way-bridge-v001"
DIRECTIONS = ("east", "west")
TRUCKS = {"east": 1, "west": 101}
CHANGE_AT = 710
WEST_GATE = 1260
RELEASE = 800
# Local slot, start step and diagram lane. Include a pair competing for
# admission to D2 and one slower vehicle moving from D4 to D3 each way.
ARRIVALS = (
    (0, 0, 1),
    (1, 0, 4),
    (2, 0, 2),
    (3, 0, 3),
    (4, 0, 5),
    (5, 1, 2),
    (6, 72, 4),
    (7, 148, 5),
    (8, 190, 1),
    (9, 300, 3),
    (10, 320, 2),
    (11, 362, 4),
)


def demand(seed, direction):
    result = []
    for local, arrival, lane in ARRIVALS:
        slot = local + TRUCKS[direction] - 1
        result.append(
            {
                **creation(
                    seed,
                    "vehicle",
                    (direction, local),
                    created_tick=arrival // STEPS,
                    created_substep=arrival % STEPS,
                    world=WORLD,
                ),
                "slot": slot,
                "arrival": arrival,
                "direction": direction,
                "lane": lane,
                "kind": "truck" if local == 1 else "car",
                "route": "through",
                "destination_lane": 3 if local == 1 else lane,
            }
        )
    return result


def station(direction, distance):
    """Signed SF-to-Oakland axis, including the front while its rear clears."""
    return distance if direction == "east" else LENGTH - distance


def spans(direction):
    first, last = (
        (DECK_START, DECK_END)
        if direction == "east"
        else (LENGTH - DECK_END, LENGTH - DECK_START)
    )
    return (("approach", 0, first), ("deck", first, last), ("receiving", last, LENGTH))


class Corridor:
    def __init__(self, seed):
        atlas = shore_inventory.inventory()
        self.version = atlas.version
        self.lanes = {}
        self.segments = []
        self.attachments = []
        by_key = {r.key: r for r in atlas.lanes}
        for direction in DIRECTIONS:
            deck = sorted(
                (
                    r
                    for r in atlas.lanes
                    if r.direction == direction and r.role == "deck"
                ),
                key=lambda r: r.slot,
            )
            if [r.slot for r in deck] != [f"D{i}" for i in range(1, 6)]:
                raise ValueError("Five unique through lanes required in each direction")
            for name, start, end in spans(direction):
                for lane, source in enumerate(deck, 1):
                    key = (direction, name, lane)
                    row = {
                        **creation(seed, "lane", key, created_tick=0, world=WORLD),
                        "key": name,
                        "direction": direction,
                        "lane": lane,
                        "start": station(direction, start),
                        "end": station(direction, end),
                        "y": (lane - 1) * LANE_SPACING,
                        "deck_id": source.id,
                        "deck_key": source.key,
                    }
                    self.lanes[key] = row
                    self.segments.append(row)
        for movement in atlas.movements:
            if movement.status == "absent":
                continue
            a, b = by_key[movement.from_lane], by_key[movement.to_lane]
            entering = a.role == "ramp"
            ramp, link = (a, b) if entering else (b, a)
            direction = movement.direction
            if (
                a.direction != direction
                or b.direction != direction
                or a.end != b.start
                or ramp.role != "ramp"
                or link.role != "deck"
            ):
                raise ValueError("Invalid shore attachment")
            lane = int(link.slot[1:])
            endpoint = self.lanes[direction, "deck", lane]
            self.attachments.append(
                {
                    "id": movement.id,
                    "created_tick": movement.created_tick,
                    "created_substep": movement.created_substep,
                    "direction": direction,
                    "shore": ramp.shore,
                    "role": "entry" if entering else "exit",
                    "lane": lane,
                    "station": endpoint["start" if entering else "end"],
                    "ramp": int(ramp.slot),
                    "name": ramp.name,
                    "ramp_id": ramp.id,
                    "deck_id": link.id,
                    "lane_id": endpoint["id"],
                    "evidence": asdict(movement.evidence),
                }
            )

    def layout(self):
        return {
            "inventory": self.version,
            "lanes": self.segments,
            "attachments": self.attachments,
            "length": LENGTH,
            "deck_start": DECK_START,
            "deck_end": DECK_END,
        }

    def locate(self, direction, row):
        x = row["x"]
        occupied = [
            name
            for name, start, end in spans(direction)
            if x >= start and x - row["length"] < end
        ]
        front = occupied[-1]
        return {
            **row,
            "direction": direction,
            "station": round(station(direction, x), 7),
            "segment": front,
            "segments": occupied,
            "lane_id": self.lanes[direction, front, row["lane"]]["id"],
            "lane_ids": [
                self.lanes[direction, name, n]["id"]
                for name in occupied
                for n in row["lanes"]
            ],
        }


def steer(body, _cars, _step):
    lane = body.trip["destination_lane"]
    return lane, "required", body.lane != lane and body.x >= CHANGE_AT


def drive(seed, direction, lookup, release):
    queries = []
    trial = Trial(
        seed,
        requests=demand(seed, direction),
        length=LENGTH,
        rear_exit=True,
        decision=steer,
        merge_ramp=False,
        record_yields=True,
        lookup=RecordingLookup(lookup, queries),
        stop_x=WEST_GATE if direction == "west" else None,
        open_step=release,
        max_steps=2401,
    )
    if any(t["status"] != "completed" for t in trial.outcomes.values()):
        raise ValueError("Bridge did not drain")
    return trial, queries


class Traffic:
    """Disjoint inputs allow each direction to advance independently.

    Commit both on the same movement clock in fixed direction and slot order.
    A drained carriageway contributes its final counts with no repeated events.
    """

    def __init__(self, seed, factory, *, workers=1, release=RELEASE):
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("Expected one or two workers")
        if type(release) is not int or not 0 <= release <= 1400:
            raise ValueError("Invalid gate time")
        self.release = release
        self.corridor = Corridor(seed)
        if workers == 1:
            streams = {d: drive(seed, d, factory(), release) for d in DIRECTIONS}
        else:
            with ThreadPoolExecutor(max_workers=2) as pool:
                tasks = {
                    d: pool.submit(drive, seed, d, factory(), release)
                    for d in reversed(DIRECTIONS)
                }
                streams = {d: tasks[d].result() for d in DIRECTIONS}
        self.queries = list(
            merge(*(streams[d][1] for d in DIRECTIONS), key=lambda q: q.step)
        )
        self.trials = {d: streams[d][0] for d in DIRECTIONS}
        self.requests = [r for trial in self.trials.values() for r in trial.requests]
        self.end = max(t.end for t in self.trials.values())
        self.frames = [self._commit(step) for step in range(self.end + 1)]

    def _commit(self, step):
        vehicles = []
        events = []
        counts = {}
        for direction, trial in self.trials.items():
            f = trial.at(step)
            c = f["counts"].copy()
            c["brake_events"] = c.pop("braking")
            c["unfinished"] = c["requested"] - c["completed"]
            counts[direction] = c
            if step > trial.end:
                continue
            vehicles.extend(self.corridor.locate(direction, v) for v in f["vehicles"])
            events.extend({**e, "direction": direction} for e in f["events"])
        return {
            "step": step,
            "substep": step % STEPS,
            "west_open": step >= self.release,
            "vehicles": vehicles,
            "events": events,
            "counts": counts,
        }
