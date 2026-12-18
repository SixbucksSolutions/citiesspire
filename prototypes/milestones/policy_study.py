"""Compare detour policies against a single matched early-warning scenario."""

import argparse
import json
from dataclasses import asdict

from detour import stock
from example_policy import SurfaceLimit
from replay import paired
from replay_inputs import suite
from traffic import RUN_LENGTH
from trip_report import compare_trips
from warning import EARLY_TICK


def queues(ticks):
    return {
        road: {
            "peak": max(
                sum(
                    p["road"] == road and p["speed"] == 0
                    for p in step["occupancy"].values()
                )
                for tick in ticks
                for step in tick["steps"]
            ),
            "wait": ticks[-1]["roads"][road]["wait"],
        }
        for road in ("surface", "freeway")
    }


def experiment(case, policy, workers, trace, label):
    records = []

    def capture(left, right, one_ns, many_ns):
        records.append(left)
        if trace:
            trace.emit(
                "policy_tick",
                left["tick"],
                policy_name=label,
                reference=left,
                candidate=right if left != right else None,
                matched=left == right,
                one_ns=one_ns,
                many_ns=many_ns,
            )

    result = paired(case, workers, inspect_tick=capture, policy=policy)
    result["queues"] = queues(records)
    return result, records


def study(seed, candidate, *, workers=4, trace=None):
    """Only the callable changes between the two pairs of replays."""
    case = next(c for c in suite(seed) if (EARLY_TICK, "warn") in c.commands)
    if trace:
        trace.emit(
            "run_start",
            0,
            scenario="detour_policy",
            inputs=asdict(case),
            workers=workers,
            surface_limit=candidate.maximum
            if isinstance(candidate, SurfaceLimit)
            else None,
        )
    try:
        baseline, first = experiment(case, stock, workers, trace, "stock")
        replacement, second = experiment(case, candidate, workers, trace, "candidate")
        result = {"stock": baseline, "candidate": replacement, "report": None}
        summary = {
            "matched_ticks": baseline["matched_ticks"] + replacement["matched_ticks"],
            "total_ticks": RUN_LENGTH * 2,
        }
        if not baseline["difference"] and not replacement["difference"]:
            if (
                baseline["choice"]["observation"]
                != replacement["choice"]["observation"]
            ):
                raise ValueError("policies received different observations")
            report = compare_trips(first, second)
            result["report"] = report
            groups = report["groups"]
            total = groups["total"]
            summary.update(
                completed=total["paired_completed"],
                changed=groups["changed"]["paired_completed"],
                unfinished=len(report["unfinished"]),
                gainers=total["gainers"],
                losers=total["losers"],
                ticks_gained=total["ticks_gained"],
                ticks_lost=total["ticks_lost"],
                stock_route=baseline["choice"]["route"],
                candidate_route=replacement["choice"]["route"],
            )
        if isinstance(candidate, SurfaceLimit):
            summary["surface_limit"] = candidate.maximum
        result["summary"] = summary
        if trace:
            trace.finish("complete", RUN_LENGTH, policy=summary, comparison=result)
        return result
    finally:
        if trace and not trace.closed:
            trace.finish("error", 0)


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--limit",
        type=int,
        choices=(0, 1),
        default=0,
        help="maximum vehicles already on the surface road",
    )
    parser.add_argument("--workers", type=int, default=4, choices=(2, 4, 8, 16))
    return parser.parse_args()


if __name__ == "__main__":
    args = arguments(__doc__)
    results = study(args.seed, SurfaceLimit(args.limit), workers=args.workers)
    print(json.dumps(results, sort_keys=True))
    raise SystemExit(1 if results["report"] is None else 0)
