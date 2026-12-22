"""FIFO finite-storage bridge planning model; capacities are scenario assumptions.

This is an aggregate point-queue model, not calibrated car following. The 7.2 km
crossing takes seven free-flow minutes; approaches and exits take three each.
Trucks consume two service headways (one storage slot). Feeder and exit capacity
stay fixed when lanes change. Internal rational clocks preserve nominal rates;
public events round up to whole seconds. Prior FIFO transfers alone determine
each journey: no departure forecast, lane changing, or request lookahead.
"""

from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from day_demand import DemandSample
from street_catalog import Part

FEED_SECONDS = 180
DECK_SECONDS = 420
EXIT_SECONDS = 180
FREE_SECONDS = FEED_SECONDS + DECK_SECONDS + EXIT_SECONDS
_CLOCK = 1950  # Exact service times for 10800, 12000, 6500, 7500 and 1800 vph.


@dataclass(frozen=True, slots=True)
class Journey:
    request: DemandSample
    lane: int
    admitted: int
    entered: int
    received: int
    finished: int


def settings(direction: str, lanes: int) -> dict:
    if direction not in ("west", "east"):
        raise ValueError("Expected west or east")
    if type(lanes) is not int or not 1 <= lanes <= 6:
        raise ValueError("Expected one through six lanes")
    return {
        "model": "bay-fifo-v1",
        "feeder_vph": 10800 if direction == "west" else 12000,
        "exit_vph": 6500 if direction == "west" else 7500,
        "lane_vph": 1800,
        "feed_slots": 600,
        "deck_slots": 900 * lanes,
        "exit_slots": 500,
        "truck_headways": 2,
        "truck_storage_slots": 1,
        "feed_seconds": FEED_SECONDS,
        "deck_seconds": DECK_SECONDS,
        "exit_seconds": EXIT_SECONDS,
        "storage_rule": "FIFO point queues; assumed vehicle slots, not surveyed",
        "service_rule": "previous vehicle occupies service headway; trucks double",
        "time_rule": "exact rational internal clock; public seconds rounded up",
    }


def lane_parts(direction: str, lanes: int) -> tuple[Part, ...]:
    settings(direction, lanes)
    return tuple(
        Part(f"bay_{direction}_{index}", "travel", 3.6, direction, "all")
        for index in range(1, lanes + 1)
    )


def _second(clock: int) -> int:
    return (clock + _CLOCK - 1) // _CLOCK


def simulate(
    requests: Sequence[DemandSample], direction: str, lanes: int
) -> Iterator[Journey]:
    config = settings(direction, lanes)
    # Each bounded deque holds the release events for that reservoir. Once full,
    # its oldest release is the earliest admission possible for the next vehicle.
    feed: deque[int] = deque(maxlen=config["feed_slots"])
    deck: deque[int] = deque(maxlen=config["deck_slots"])
    exits: deque[int] = deque(maxlen=config["exit_slots"])
    lane_ready = [0] * lanes
    feeder_ready = exit_ready = last_entered = last_received = 0
    last_request = -1
    for request in requests:
        if type(request.second) is not int or request.second < last_request:
            raise ValueError("Requests must have ordered nonnegative integer seconds")
        if request.second < 0:
            raise ValueError("Requests must have ordered nonnegative integer seconds")
        last_request = request.second
        factor = 2 if request.truck else 1
        admitted = max(
            request.second * _CLOCK,
            feeder_ready,
            feed[0] if len(feed) == feed.maxlen else 0,
        )
        lane = lane_ready.index(min(lane_ready))
        entered = max(
            admitted + FEED_SECONDS * _CLOCK,
            lane_ready[lane],
            last_entered,
            deck[0] if len(deck) == deck.maxlen else 0,
        )
        received = max(
            entered + DECK_SECONDS * _CLOCK,
            last_received,
            exits[0] if len(exits) == exits.maxlen else 0,
        )
        finished = max(received + EXIT_SECONDS * _CLOCK, exit_ready)
        feeder_ready = admitted + factor * (3600 * _CLOCK // config["feeder_vph"])
        lane_ready[lane] = entered + factor * (3600 * _CLOCK // config["lane_vph"])
        exit_ready = finished + factor * (3600 * _CLOCK // config["exit_vph"])
        last_entered, last_received = entered, received
        feed.append(entered)
        deck.append(received)
        exits.append(finished)
        yield Journey(
            request,
            lane + 1,
            _second(admitted),
            _second(entered),
            _second(received),
            _second(finished),
        )
