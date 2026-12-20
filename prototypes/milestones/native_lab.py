"""Profile and time the accepted four-policy lane replay with one swappable lookup."""

import argparse
import cProfile
import gc
import hashlib
import json
import platform
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import choice_study
from choice_flow import MODES, ahead


def profile(seed=42, runs=1):
    """Measure function calls and self time on the default, uninstrumented rules."""
    if runs < 1:
        raise ValueError("Use a positive repetition count")
    profiler = cProfile.Profile()
    for _ in range(runs):
        profiler.runcall(choice_study.Study, seed)
    entries = profiler.getstats()
    selected = next(e for e in entries if e.code is ahead.__code__)
    return {
        "seed": seed,
        "python": platform.python_version(),
        "runs": runs,
        "lookup_calls": selected.callcount,
        "lookup_self_s": selected.inlinetime,
        "lookup_cumulative_s": selected.totaltime,
        "total_profiled_s": sum(e.inlinetime for e in entries),
        "by_self_time": [
            {
                "file": Path(e.code.co_filename).name
                if not isinstance(e.code, str)
                else "builtin",
                "function": e.code if isinstance(e.code, str) else e.code.co_name,
                "calls": e.callcount,
                "self_s": e.inlinetime,
            }
            for e in sorted(entries, key=lambda e: -e.inlinetime)[:8]
        ],
    }


def simulate(seed, library=None):
    if library is None:
        return choice_study.Study(seed)
    return choice_study.Study(seed, lookup_factory=lambda _mode: library.lookup())


def fingerprint(study):
    digest = hashlib.sha256()
    for step in study.turns():
        digest.update(step)
    return digest.hexdigest()


def _same_run(ref, other):
    """Bound every timing to identical work, including all full-precision outcomes."""
    for mode in MODES:
        a, b = ref.trials[mode], other.trials[mode]
        if a.requests != b.requests or a.frames != b.frames or a.outcomes != b.outcomes:
            raise ValueError(
                f"Different {mode} replay. Run the comparison for evidence."
            )


def benchmark(study, pairs=4):
    """Time four-policy construction only, including native preparation and calls.

    Warm both implementations, alternate their order, then check all recorded
    frames and outcomes outside the timed region. Do not time the observer.
    """
    if type(pairs) is not int or pairs < 2 or pairs % 2:
        raise ValueError("Use an even number of pairs, at least two")
    if not study.result["passed"]:
        raise ValueError("Resolve replay differences before comparing cost")
    runs = {"python": None, "rust": study.library}
    ref = study.reference
    for lib in runs.values():
        warm = simulate(study.seed, lib)
        _same_run(ref, warm)
        del warm
    timings = {name: [] for name in runs}
    for i in range(pairs):
        for name in tuple(runs) if i % 2 == 0 else tuple(reversed(runs)):
            lib = runs[name]
            gc.collect()
            start = perf_counter_ns()
            result = simulate(study.seed, lib)
            elapsed = perf_counter_ns() - start
            _same_run(ref, result)
            timings[name].append(elapsed)
            del result
    return {
        "seed": study.seed,
        "pairs": pairs,
        "python": platform.python_version(),
        "toolchain": study.library.toolchain,
        "machine": platform.machine(),
        "platform": platform.system(),
        "processor": platform.processor(),
        "scope": "all four traffic simulations including native state updates and calls",
        "samples_ns": timings,
        "python_us": round(median(timings["python"]) / 1000),
        "rust_us": round(median(timings["rust"]) / 1000),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--backend", choices=("compare", "python", "rust"), default="compare"
    )
    parser.add_argument(
        "--profile",
        action="store_true",
        help="Only profile the default Python calculation",
    )
    parser.add_argument("--benchmark", type=int, default=0, metavar="PAIRS")
    parser.add_argument(
        "--inject",
        action="store_true",
        help="Also check a deliberately altered copy of a record",
    )
    args = parser.parse_args()
    if (args.benchmark or args.inject) and (args.profile or args.backend != "compare"):
        parser.error("Benchmark and mismatch demonstration require comparison mode")
    if args.benchmark and (args.benchmark < 2 or args.benchmark % 2):
        parser.error("Choose an even number of benchmark pairs, at least two")
    if args.profile:
        if args.backend == "rust":
            parser.error("Profiling uses the Python reference")
        print(json.dumps(profile(args.seed), indent=2))
        return
    if args.backend == "python":
        ref = simulate(args.seed)
        payload = {
            "backend": "python",
            "report": ref.report(),
            "turns_sha256": fingerprint(ref),
        }
    else:
        from native_leader import build
        from native_study import Study

        library = build()
        if args.backend == "rust":
            rust = simulate(args.seed, library)
            payload = {
                "backend": "rust",
                "toolchain": library.toolchain,
                "report": rust.report(),
                "turns_sha256": fingerprint(rust),
            }
        else:
            comparison = Study(args.seed, library=library)
            payload = {
                "backend": "compare",
                "toolchain": library.toolchain,
                "seed": args.seed,
                "result": comparison.result,
            }
            if not comparison.result["passed"]:
                print(json.dumps(payload, indent=2, allow_nan=False))
                raise SystemExit(1)
            if args.inject:
                payload["test_copy"] = comparison.inject()
            if args.benchmark:
                payload["benchmark"] = benchmark(comparison, args.benchmark)
    print(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False))
    if args.inject and not payload["test_copy"]["detected"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
