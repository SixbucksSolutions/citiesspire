"""Compare physical traffic replays on one and several local worker threads."""

import argparse
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import get_ident
from time import perf_counter_ns
from typing import Protocol, cast

import incident
import warning
from detour import stock
from replay_inputs import ReplayCase, from_trace, suite
from road_metrics import TrafficStats
from traffic import RUN_LENGTH


def _batch(work, inputs):
    return get_ident(), work(inputs)


class Workers:
    """Rotate nonempty batches among dedicated threads, collect in completion order."""

    def __init__(self, count, stack):
        if not 1 <= count <= 64:
            raise ValueError("choose 1 to 64 local workers")
        self.pools = [
            stack.enter_context(ThreadPoolExecutor(max_workers=1)) for _ in range(count)
        ]
        # Exclude thread creation from timed ticks. Count only actual work below.
        for pool in self.pools:
            pool.submit(get_ident).result()
        self.used = set()
        self.jobs = 0

    def dispatch(self, work, inputs):
        items = tuple(inputs)
        width = min(len(self.pools), len(items))
        futures = []
        for offset in range(width):
            pool = self.pools[self.jobs % len(self.pools)]
            futures.append(pool.submit(_batch, work, items[offset::width]))
            self.jobs += 1
        results = []
        for future in as_completed(futures):
            worker, batch = future.result()
            self.used.add(worker)
            results.extend(batch)
        return results


def _step(sample):
    return {
        "blocked": sample.blocked,
        "grant": sample.grant,
        "merges": sample.merges,
        "outside": sample.outside,
        "departures": [trip.id for trip in sample.departures],
        "occupancy": {
            ident: {
                "road": road,
                "slot": body.trip.slot,
                "kind": body.trip.kind,
                "front": body.front,
                "speed": body.speed,
                "lane": getattr(body, "lane", 0),
                "lateral": getattr(body, "lateral", 0),
            }
            for ident, (road, body) in sorted(sample.bodies.items())
        },
    }


class _ForecastSource(Protocol):
    forecasts: dict


def _snapshot(city, flow, event, reading):
    freeway = flow.freeway if isinstance(flow, warning.WarningFlow) else flow
    # Factory models can publish either extension without inheriting the stock model.
    decisions = getattr(flow, "decisions", None)
    city_feed = getattr(flow, "city_feed", None)
    choice = None
    entrants = None
    if decisions is not None:
        entrants = {ident: asdict(decisions[ident]) for ident in event["arrivals"]}
    elif isinstance(flow, warning.WarningFlow):
        choice = {
            "driver": flow.target_id,
            "report": flow.report_tick,
            "reported_block": flow.reported_block,
            "fork": flow.arrival_tick,
            "route": flow.route,
            "observation": asdict(flow.observation) if flow.observation else None,
            "reason": flow.decision.reason if flow.decision else None,
            "arrival": flow.departure_tick,
            "arrival_step": flow.departure_substep,
        }
    return {
        "tick": city.tick,
        "choice": choice,
        **({"decisions": entrants} if entrants is not None else {}),
        **(
            {"signal": flow.signal} if getattr(flow, "signal", None) is not None else {}
        ),
        **(
            {
                "city_feed": asdict(city_feed),
                "forecasts": cast(_ForecastSource, flow).forecasts,
            }
            if city_feed is not None
            else {}
        ),
        "steps": [_step(sample) for sample in flow.frames[1:]],
        "events": event,
        "waiting": [v._asdict() for v in city.waiting],
        "merge": {
            "requested": freeway.requested,
            "held": sorted(freeway._held),
            "next_lane": freeway._turn,
            "admission": freeway._admission,
        },
        "roads": {name: asdict(r) for name, r in reading.roads.items()},
        "completed": reading.completed,
        "wait": reading.wait,
    }


@dataclass
class Run:
    ticks: list
    durations: list
    workers_used: int
    jobs: int

    def timing(self):
        worst = max(self.durations)
        return {
            "workers_used": self.workers_used,
            "jobs": self.jobs,
            "worst_tick": self.durations.index(worst) + 1,
            "worst_ms": worst / 1_000_000,
        }


class Replay:
    """One live simulation. Inputs at boundary N apply before turn N+1."""

    def __init__(
        self,
        case,
        dispatch,
        *,
        policy=stock,
        flow_factory: Callable[..., warning.WarningFlow] = warning.WarningFlow,
    ):
        if case.scenario not in ("last_exit", "blocked_lane"):
            raise ValueError("unknown replay scenario")
        has_fork = case.scenario == "last_exit"
        setup = (
            ((0, "build_surface"), (0, "build_freeway"))
            if has_fork
            else ((0, "build_freeway"),)
        )
        if case.commands[: len(setup)] != setup:
            raise ValueError("unexpected initial roads")
        self.case = case
        self.dispatch = dispatch
        self.city = incident.make_city(case.seed, include_surface=has_fork)
        if has_fork:
            self.flow = flow_factory(case.seed, dispatch=dispatch, policy=policy)
            self.flow.automatic_closure = False
            self.freeway = self.flow.freeway
        else:
            self.flow = self.freeway = incident.IncidentFlow(dispatch=dispatch)
        self.inputs = {}
        for after, cmd in case.commands[len(setup) :]:
            if type(after) is not int or not 0 <= after < RUN_LENGTH:
                raise ValueError("command outside replay window")
            if cmd not in ("block_right", "clear_right") and not (
                has_fork and cmd == "warn"
            ):
                raise ValueError("unsupported replay command")
            self.inputs.setdefault(after, []).append(cmd)
        self.stats = TrafficStats(case.seed)

    def advance(self):
        tick = self.city.tick
        if tick >= RUN_LENGTH:
            raise ValueError("replay is complete")
        for cmd in self.inputs.get(tick, ()):
            if cmd == "warn":
                # The constructor only accepts warn on a fork with a warning factory.
                cast(warning.WarningFlow, self.flow).warn(tick)
            else:
                self.freeway.set_blocked(cmd == "block_right")
        event = self.city.step(self.dispatch, flow=self.flow)
        self.stats.record(self.city.tick, self.flow.frames, event["arrivals"])
        return event

    def snapshot(self, event):
        return _snapshot(self.city, self.flow, event, self.stats.current)


def simulate(
    case: ReplayCase,
    count: int,
    *,
    policy=stock,
    flow_factory: Callable[..., warning.WarningFlow] = warning.WarningFlow,
) -> Run:
    """Rebuild the approved road layout and apply commands after the named ticks."""
    timing = []
    records = []
    with ExitStack() as stack:
        team = Workers(count, stack)
        engine = Replay(case, team.dispatch, policy=policy, flow_factory=flow_factory)
        for _ in range(RUN_LENGTH):
            start = perf_counter_ns()
            event = engine.advance()
            timing.append(perf_counter_ns() - start)
            records.append(engine.snapshot(event))
    return Run(records, timing, len(team.used), team.jobs)


def first_change(left, right, path=""):
    """Locate one differing value in a pair of committed records."""
    if isinstance(left, dict) and isinstance(right, dict):
        for key in dict.fromkeys([*left, *right]):
            if key not in left or key not in right or left[key] != right[key]:
                return first_change(
                    left.get(key, "<missing>"),
                    right.get(key, "<missing>"),
                    f"{path}.{key}",
                )
    elif isinstance(left, list) and isinstance(right, list):
        for i, (a, b) in enumerate(zip(left, right, strict=False)):
            if a != b:
                return first_change(a, b, f"{path}[{i}]")
        if len(left) != len(right):
            return first_change(len(left), len(right), path + ".length")
    return {"field": path.lstrip("."), "one": left, "many": right}


def compare(case, one, many):
    if len(one.ticks) != RUN_LENGTH or len(many.ticks) != RUN_LENGTH:
        raise ValueError("incomplete replay")
    difference = None
    for i, (left, right) in enumerate(zip(one.ticks, many.ticks, strict=True), 1):
        if left != right:
            difference = {"tick": i, **first_change(left, right)}
            for step, (a, b) in enumerate(
                zip(left["steps"], right["steps"], strict=False), 1
            ):
                if a != b:
                    difference["first_different_substep"] = step
                    break
            break
    return {
        "case": asdict(case),
        "matched_ticks": sum(
            a == b for a, b in zip(one.ticks, many.ticks, strict=True)
        ),
        "difference": difference,
        "one": one.timing(),
        "many": many.timing(),
        "completed": one.ticks[-1]["completed"],
        "wait": one.ticks[-1]["wait"],
        "choice": one.ticks[-1]["choice"],
    }


def paired(
    case,
    workers,
    trace=None,
    *,
    inspect_tick=None,
    policy=stock,
    flow_factory: Callable[..., warning.WarningFlow] = warning.WarningFlow,
):
    if not 2 <= workers <= 64:
        raise ValueError("choose 2 to 64 workers for comparison")
    one = simulate(case, 1, policy=policy, flow_factory=flow_factory)
    many = simulate(case, workers, policy=policy, flow_factory=flow_factory)
    if one.workers_used != 1 or many.workers_used != workers:
        raise RuntimeError("requested workers did not execute simulation jobs")
    result = compare(case, one, many)
    if inspect_tick:
        for i, (a, b) in enumerate(zip(one.ticks, many.ticks, strict=True)):
            inspect_tick(a, b, one.durations[i], many.durations[i])
    if trace:
        for i, (a, b) in enumerate(zip(one.ticks, many.ticks, strict=True)):
            trace.emit(
                "replay_tick",
                i + 1,
                case=case.name,
                reference=a,
                candidate=b if a != b else None,
                matched=a == b,
                one_ns=one.durations[i],
                many_ns=many.durations[i],
            )
        trace.emit("replay_case", RUN_LENGTH, result=result)
    return result


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--workers", type=int, default=4, help="local threads to compare with one"
    )
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--seed", type=int, default=42)
    inputs.add_argument(
        "--trace", type=Path, help="replay commands from one completed map JSONL"
    )
    args = parser.parse_args()
    if not 2 <= args.workers <= 64:
        parser.error("--workers must be between 2 and 64")
    try:
        cases = (from_trace(args.trace),) if args.trace else suite(args.seed)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    return cases, args.workers


def main():
    cases, workers = arguments(__doc__)
    failed = False
    for case in cases:
        result = paired(case, workers)
        print(json.dumps(result, sort_keys=True), flush=True)
        failed |= result["difference"] is not None
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
