"""A deterministic, in-memory run from the peninsula to the Bay Bridge."""

import argparse
import json
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from demo import GATEWAYS, STOCK, two_way
from milestones import MilestoneSystem
from roads import Connectivity
from turn import BRIDGE_CAPACITY, DEFAULT_GRAPH, TurnGraph, Vehicle

PACKS = (STOCK, STOCK.with_name("example-mod.toml"))
RUN_LENGTH = 60
SPEEDS = {"1": 1, "2": 2, "3": 4}
SECOND_NS = 1_000_000_000


def road_edits():
    approaches = two_way("us101", "junction", "freeway")
    streets = approaches + two_way("junction", "bay_bridge", "surface")
    bypass = streets + two_way("junction", "bay_bridge", "freeway")
    return {
        1: Connectivity(GATEWAYS, ()),
        6: Connectivity(GATEWAYS, streets),
        11: Connectivity(GATEWAYS, bypass),
        21: Connectivity(GATEWAYS, bypass + two_way("i280", "junction", "ramp")),
    }


EDITS = road_edits()


def roads_at(tick):
    return EDITS[max(edit for edit in EDITS if edit <= tick)]


def compute(work, inputs, *, pool, partitions):
    """Only the dispatcher knows about partition sizes or completion order."""
    batch_size = max(1, (len(inputs) + partitions - 1) // partitions)
    jobs = [
        pool.submit(work, inputs[start : start + batch_size])
        for start in range(0, len(inputs), batch_size)
    ]
    return [result for job in as_completed(jobs) for result in job.result()]


@dataclass
class City:
    seed: int
    graph: TurnGraph = field(default_factory=TurnGraph.load)
    tick: int = 0
    waiting: tuple[Vehicle, ...] = ()
    milestones: MilestoneSystem = field(default_factory=lambda: MilestoneSystem(PACKS))
    interactive: bool = False
    route: str = field(default="none", init=False)
    ramp: bool = field(default=False, init=False)
    roads: Connectivity = field(
        default_factory=lambda: Connectivity(GATEWAYS, ()), init=False
    )

    def build(self, stage: str) -> bool:
        """Add a connection between turns; return whether topology changed."""
        if not self.interactive:
            raise ValueError("building requires interactive mode")
        if stage not in ("surface", "freeway", "ramp"):
            raise ValueError("stage must be surface, freeway or ramp")
        if stage == "ramp":
            if self.route == "none":
                return False
            additions = two_way("i280", "junction", "ramp")
        elif stage == "surface":
            if self.route != "none":
                return False
            additions = two_way("us101", "junction", "freeway") + two_way(
                "junction", "bay_bridge", "surface"
            )
        else:
            additions = two_way("us101", "junction", "freeway") + two_way(
                "junction", "bay_bridge", "freeway"
            )
        links = self.roads.links + tuple(
            link for link in additions if link not in self.roads.links
        )
        if links == self.roads.links:
            return False
        self.roads = Connectivity(GATEWAYS, links)
        if stage == "ramp":
            self.ramp = True
        else:
            self.route = stage
        self.milestones.roads_changed(self.roads)
        return True

    def step(self, dispatch, *, flow=None) -> dict:
        """Resolve a whole turn before publishing any changes."""
        tick = self.tick + 1
        roads = self.roads if self.interactive else roads_at(tick)
        capacity = (
            1 if self.interactive and self.route == "surface" else BRIDGE_CAPACITY
        )
        options = {"capacity": capacity} if self.interactive else {}
        if flow is not None:
            options.update(flow=flow, capacity=capacity)
        outputs = self.graph.run(
            tick=tick,
            seed=self.seed,
            roads=roads,
            previous_queue=self.waiting,
            dispatch=dispatch,
            **options,
        )
        arrivals = outputs["arrivals"]
        crossings = outputs["crossings"]
        waiting = outputs["waiting"]
        if len(crossings) > capacity or sorted(
            crossings + waiting, key=lambda v: v.slot
        ) != sorted(self.waiting + arrivals, key=lambda v: v.slot):
            raise ValueError("turn must conserve vehicles and respect bridge capacity")
        if not self.interactive and tick in EDITS:
            self.milestones.roads_changed(roads)
        sweep = self.milestones.advance(tick)
        self.waiting = waiting
        self.tick = tick
        return {
            "tick": tick,
            "arrivals": [trip.id for trip in arrivals],
            "crossings": [trip._asdict() for trip in crossings],
            "waiting": len(waiting),
            "awards": [rule.id for rule in sweep.unlocked] if sweep else [],
        }


@dataclass
class Clock:
    """Pace whole ticks without passing wall time or speed into game logic."""

    speed: int = 1
    paused: bool = False
    progress_ns: int = 0
    completions: deque[int] = field(default_factory=lambda: deque(maxlen=9))

    def control(self, key: str):
        if key == " ":
            self.paused = not self.paused
        elif key in SPEEDS:
            self.speed = SPEEDS[key]
        else:
            return
        self.completions.clear()

    def completed(self, now_ns: int) -> float | None:
        """Simulation seconds per wall second over the last eight intervals."""
        self.completions.append(now_ns)
        elapsed = now_ns - self.completions[0]
        if elapsed:
            return (len(self.completions) - 1) * SECOND_NS / elapsed
        return None

    def due(self, elapsed_ns: int) -> bool:
        if self.paused:
            return False
        self.progress_ns += elapsed_ns * self.speed
        if self.progress_ns < SECOND_NS:
            return False
        # Under load, run late instead of skipping updates or building a backlog.
        self.progress_ns %= SECOND_NS
        return True


def play(city, dispatch, keyboard, speed):
    clock = Clock(speed)
    print(
        "Bay Bridge  |  Space pause/resume  |  1 = 1x   2 = 2x   3 = 4x  |  Ctrl+C exit"
    )
    previous = time.monotonic_ns()
    while city.tick < RUN_LENGTH:
        now = time.monotonic_ns()
        elapsed = now - previous
        previous = now
        while keyboard.kbhit():
            clock.control(keyboard.getwch())
            label = "Paused" if clock.paused else "Running"
            print(f"{label} at {clock.speed}x")
            elapsed = 0
        if not clock.due(elapsed):
            remaining = (SECOND_NS - clock.progress_ns) / (clock.speed * SECOND_NS)
            time.sleep(0.02 if clock.paused else min(0.02, remaining))
            continue
        event = city.step(dispatch)
        rate = clock.completed(time.monotonic_ns())
        actual = "measuring" if rate is None else f"{rate:.1f}x"
        crossings = ", ".join(
            f"{v['kind']} #{v['id']} from {v['origin']}" for v in event["crossings"]
        )
        print(
            f"{city.tick:2}/{RUN_LENGTH}  Target {clock.speed}x  Actual {actual}  "
            f"Waiting {len(city.waiting):2}  |  {crossings or 'No crossings'}"
        )
        for badge in event["awards"]:
            print(f"       Milestone earned: {badge}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--graph", type=Path, default=DEFAULT_GRAPH, help="TOML turn graph"
    )
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--speed", type=int, choices=tuple(SPEEDS.values()), default=1)
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Run unpaced and print events for comparison",
    )
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    try:
        city = City(args.seed, TurnGraph.load(args.graph))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        dispatch = partial(compute, pool=pool, partitions=args.workers)
        if sys.platform == "win32" and sys.stdin.isatty() and not args.batch:
            import msvcrt

            play(city, dispatch, msvcrt, args.speed)
        else:
            while city.tick < RUN_LENGTH:
                print(json.dumps(city.step(dispatch), sort_keys=True))


if __name__ == "__main__":
    main()
