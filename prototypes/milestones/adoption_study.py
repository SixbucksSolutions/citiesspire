"""Replay the same incident with three nested groups of navigation users."""

import argparse
import json
from collections.abc import Callable
from dataclasses import asdict
from functools import partial

from adoption import AdoptionFlow
from detour import stock
from motion import STEPS
from policy_study import queues
from replay import paired
from replay_inputs import suite
from traffic import RUN_LENGTH
from trip_report import compare_trips
from warning import EARLY_TICK

LEVELS = (0, 30, 100)


def _run(
    case,
    percent,
    workers,
    trace,
    policy,
    *,
    report_after=EARLY_TICK,
    flow_factory: Callable[..., AdoptionFlow] = AdoptionFlow,
):
    records = []

    def capture(left, right, one_ns, many_ns):
        records.append(left)
        if trace:
            trace.emit(
                "adoption_tick",
                left["tick"],
                percent=percent,
                reference=left,
                candidate=right if left != right else None,
                matched=left == right,
                one_ns=one_ns,
                many_ns=many_ns,
            )

    replay = paired(
        case,
        workers,
        inspect_tick=capture,
        policy=policy,
        flow_factory=partial(flow_factory, percent=percent, report_after=report_after),
    )
    decisions = {
        ident: decision
        for record in records
        for ident, decision in record["decisions"].items()
    }
    return {
        "percent": percent,
        "replay": replay,
        "decisions": decisions,
        "eligible": len(decisions),
        "guided": sum(d["guided"] for d in decisions.values()),
        "warned": sum(d["warned"] for d in decisions.values()),
        "diverted": sum(d["route"] != d["original"] for d in decisions.values()),
        "queues": queues(records),
    }, records


def trend(reports):
    """Compare only IDs completed at all three levels, in integer movement steps."""
    savings = []
    for report in reports:
        savings.append(
            {
                t["id"]: round(t["saved_ticks"] * STEPS)
                for t in report["outcomes"]
                if t["saved_ticks"] is not None
            }
        )
    common = set.intersection(*(set(row) for row in savings))
    totals = [sum(row[i] for i in common) for row in savings]
    _, mid, full = totals
    if not common:
        pattern = "unavailable"
    elif mid * full < 0:
        pattern = "sign_change"
    elif mid > 0 and full < mid:
        pattern = "smaller_gain"
    elif mid < 0 and full > mid:
        pattern = "smaller_loss"
    elif mid == full:
        pattern = "unchanged"
    else:
        pattern = "larger_gain" if full > mid else "larger_loss"
    return {
        "pattern": pattern,
        "common_completed": len(common),
        "common_saved": [n / STEPS for n in totals] if common else [None] * len(totals),
    }


def study(seed=42, *, workers=4, trace=None, policy=stock):
    """Use identical inputs and one policy. Suppress comparisons on a replay mismatch."""
    case = next(c for c in suite(seed) if (EARLY_TICK, "warn") in c.commands)
    if trace:
        trace.emit(
            "run_start",
            0,
            scenario="guidance_adoption",
            inputs=asdict(case),
            workers=workers,
            levels=LEVELS,
        )
    try:
        runs = []
        histories = []
        for level in LEVELS:
            row, records = _run(case, level, workers, trace, policy)
            runs.append(row)
            histories.append(records)
        summary = {
            "matched_ticks": sum(row["replay"]["matched_ticks"] for row in runs),
            "total_ticks": len(LEVELS) * RUN_LENGTH,
        }
        if all(row["replay"]["difference"] is None for row in runs):
            for row, ticks in zip(runs, histories, strict=True):
                row["report"] = compare_trips(histories[0], ticks)
            summary.update(trend([r["report"] for r in runs]))
        result = {"runs": runs, "summary": summary}
        if trace:
            trace.finish("complete", RUN_LENGTH, adoption=result)
        return result
    finally:
        if trace and not trace.closed:
            trace.finish("error", 0)


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--workers", type=int, default=4, choices=(2, 4, 8, 16))
    return parser.parse_args()


if __name__ == "__main__":
    args = arguments(__doc__)
    result = study(args.seed, workers=args.workers)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if "pattern" in result["summary"] else 1)
