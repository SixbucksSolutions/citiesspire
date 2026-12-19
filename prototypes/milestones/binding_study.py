"""Compare a read-only JavaScript observer and two detour policies against Python."""

import argparse
import json
import sys
from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import asdict
from pathlib import Path

from binding_replay import Run, run
from binding_wire import SCHEMA, Session, WireError
from replay_inputs import suite
from restore_check import compare_lines
from run_trace import default_directory
from scaling_study import save_mismatch
from traffic import RUN_LENGTH
from trip_report import compare_trips
from warning import EARLY_TICK

MODES = ("compare", "faults", "batch")
PROOFS = {
    "observer": "Observer attached to Python",
    "equivalent": "Stock rule in JavaScript",
    "changed": "Changed rule vs Python limit",
    "repeat": "Changed rule repeated",
    "restore": "Changed rule after restore",
}


def verify(name: str, expected: Run, actual: Run, evidence: Path | None = None):
    """Require equality for every byte, preserving the first unexpected pair."""
    matched, diff = compare_lines(expected.turns, actual.turns)
    if diff:
        root = (
            evidence
            if evidence is not None
            else default_directory().parent / "binding-differences"
        )
        i = diff["tick"] - 1
        save_mismatch(expected.turns[i], actual.turns[i], i + 1, root=root)
        raise ValueError(f"{name} mismatch at tick {i + 1}")
    return matched


def compare(
    seed=42,
    *,
    trace=None,
    session_factory: Callable[[], Session] = Session,
    evidence=None,
):
    """Only rule outputs enter the traffic state. Observers see a committed decision."""
    ref = run(seed)
    watched = run(seed, session=session_factory(), model="python", observe=True)
    equivalent = run(seed, session=session_factory())
    limited = run(seed, model="limit0.v1")
    changed = run(seed, session=session_factory(), model="limit0.v1")
    repeat = run(seed, session=session_factory(), model="limit0.v1")
    restored = run(seed, session=session_factory(), model="limit0.v1", resume=True)
    comparisons = {
        "observer": (ref, watched),
        "equivalent": (ref, equivalent),
        "changed": (limited, changed),
        "repeat": (changed, repeat),
        "restore": (changed, restored),
    }
    matches = {
        name: verify(name, left, right, evidence)
        for name, (left, right) in comparisons.items()
    }
    if watched.observer_error or watched.seen != ref.decision.route:
        raise WireError(
            watched.observer_error or "invalid",
            "Observer failed. Committed traffic matched.",
        )
    if any(
        r.observation != ref.observation
        for r in (watched, equivalent, limited, changed, repeat, restored)
    ):
        raise ValueError("Fork inputs differ across runs")
    _, diff = compare_lines(ref.turns, changed.turns)
    report = compare_trips(ref.records, changed.records)
    group = report["groups"]["total"]
    probe = next(
        row for row in report["outcomes"] if row["id"] == ref.observation.vehicle_id
    )
    if trace is not None:
        for stock, modified in zip(ref.records, changed.records, strict=True):
            trace.emit(
                "binding_tick", stock["tick"], reference=stock, candidate=modified
            )
    summary = {
        "matched": sum(matches.values()),
        "total": len(matches) * RUN_LENGTH,
        "first_change": diff["tick"] if diff else None,
        "observer": watched.seen,
        "stock": ref.decision.route,
        "changed": changed.decision.route,
        "cut": restored.cut,
        "completed": group["paired_completed"],
        "unfinished": len(report["unfinished"]),
        "gainers": group["gainers"],
        "losers": group["losers"],
        "ticks_gained": group["ticks_gained"],
        "ticks_lost": group["ticks_lost"],
    }
    return {
        "summary": summary,
        "matches": matches,
        "first_difference": diff,
        "input": asdict(ref.observation),
        "stock": asdict(ref.decision),
        "changed": asdict(changed.decision),
        "probe": probe,
        "trips": report,
    }


def experiment(mode: str, seed: int, trace=None, *, stop=None):
    """One interactive or CLI action. Faults and timings produce diagnostics only."""
    if mode not in MODES:
        raise ValueError("Unknown experiment")
    if trace:
        case = next(c for c in suite(seed) if (EARLY_TICK, "warn") in c.commands)
        trace.emit(
            "run_start",
            0,
            scenario="rule_lab",
            inputs=asdict(case),
            variants=["stock.v1", "limit0.v1"],
            contract=SCHEMA,
            operation=mode,
        )

    def session():
        # Closing the dashboard stops new batches. No decision is substituted.
        if stop is not None and stop.is_set():
            raise CancelledError
        return Session(stop=stop)

    try:
        tick = 0
        if mode == "compare":
            result = compare(seed, trace=trace, session_factory=session)
            tick = RUN_LENGTH
        elif mode == "faults":
            from binding_lab import faults

            rows = faults(seed, stop=stop)
            if not rows:
                raise ValueError("No delivery cases ran")
            result = {
                "rows": rows,
                "summary": {
                    "passed": sum(bool(r["passed"]) for r in rows),
                    "cases": len(rows),
                },
            }
        else:
            from binding_lab import benchmark

            rows = benchmark(seed, stop=stop)
            if not rows:
                raise ValueError("No batch sizes ran")
            result = {
                "rows": rows,
                "summary": {
                    "sizes": len(rows),
                    "largest": max(r["size"] for r in rows),
                },
            }
        if stop is not None and stop.is_set():
            raise CancelledError
        result.update(mode=mode, seed=seed)
        if trace:
            trace.finish(
                "complete",
                tick,
                binding={"mode": mode, **result["summary"]},
                result=result,
            )
        return result
    except CancelledError:
        if trace and not trace.closed:
            trace.finish("window_close", 0)
        raise
    except Exception as error:
        if trace and not trace.closed:
            trace.finish(
                "error",
                0,
                binding={
                    "mode": mode,
                    "error": error.code if isinstance(error, WireError) else "check",
                },
            )
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--mode", choices=(*MODES, "all"), default="compare")
    args = parser.parse_args()
    try:
        modes = MODES if args.mode == "all" else (args.mode,)
        result = {mode: experiment(mode, args.seed) for mode in modes}
    except (WireError, ValueError, RuntimeError, OSError) as error:
        print(
            f"Binding check stopped ({getattr(error, 'code', 'check')}): {error}",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    return int(
        any(not row["passed"] for row in result.get("faults", {}).get("rows", ()))
    )


if __name__ == "__main__":
    raise SystemExit(main())
