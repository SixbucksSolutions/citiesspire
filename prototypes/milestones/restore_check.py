"""Compare uninterrupted and checkpointed traffic as exact turn JSONL bytes."""

import argparse
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from replay import Replay, Workers, first_change
from replay_inputs import from_trace, suite
from sim_identity import json_bytes
from traffic import RUN_LENGTH
from traffic_checkpoint import MAX_BYTES, checkpoint, commit, restore


def resume(path, workers):
    """Only execute turns after the saved boundary, even in a fresh process."""
    with ExitStack() as stack:
        with path.open("rb") as source:
            saved = source.read(MAX_BYTES + 1)
        engine = restore(saved, Workers(workers, stack).dispatch)
        while engine.city.tick < RUN_LENGTH:
            yield commit(engine)


def compare_lines(reference, candidate):
    matches = 0
    difference = None
    tick = 0
    for tick, (a, b) in enumerate(zip(reference, candidate, strict=True), 1):
        if a == b:
            matches += 1
        elif difference is None:
            offset = next(
                (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y),
                min(len(a), len(b)),
            )
            difference = {
                "tick": tick,
                "byte": offset,
                "field": first_change(json.loads(a), json.loads(b))["field"]
                or "encoding",
            }
    if tick != RUN_LENGTH:
        raise ValueError("Incomplete turn stream")
    return matches, difference


def verify(case, cut, workers, directory):
    """Run both prefixes independently and cross a real save/load boundary."""
    if type(cut) is not int or not 0 <= cut < RUN_LENGTH:
        raise ValueError("Save at a committed boundary from 0 through 59")
    directory.mkdir()
    saved = directory / "checkpoint.json"
    baseline = directory / "uninterrupted.jsonl"
    restored = directory / "restored.jsonl"
    with ExitStack() as stack, baseline.open("xb") as out:
        original = Replay(case, Workers(1, stack).dispatch)
        for _ in range(RUN_LENGTH):
            out.write(commit(original))
    with restored.open("xb") as out:
        with ExitStack() as stack:
            first = Replay(case, Workers(1, stack).dispatch)
            for _ in range(cut):
                out.write(commit(first))
            saved.write_bytes(checkpoint(first))
        out.writelines(resume(saved, workers))
    with baseline.open("rb") as reference, restored.open("rb") as candidate:
        matched, difference = compare_lines(reference, candidate)
        suffix_match = True
        if difference:
            reference.seek(0)
            candidate.seek(0)
            suffix_match = all(
                a == b
                for i, (a, b) in enumerate(zip(reference, candidate, strict=True))
                if i >= cut
            )
    return {
        "case": case.name,
        "seed": case.seed,
        "saved_tick": cut,
        "resumed_workers": workers,
        "matched_ticks": matched,
        "total_ticks": RUN_LENGTH,
        "matching_suffix": suffix_match,
        "first_difference": difference,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workers", type=int, default=4, help="worker count after restore"
    )
    parser.add_argument("--output", type=Path, help="new proof directory to retain")
    parser.add_argument(
        "--write", type=Path, help="new file to receive resumed turns instead of stdout"
    )
    parser.add_argument(
        "--tick", type=int, help="checkpoint after this turn, default 30"
    )
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--seed", type=int)
    inputs.add_argument(
        "--trace", type=Path, help="completed closure or last-exit demo trace"
    )
    inputs.add_argument(
        "--resume", type=Path, help="read checkpoint and print remaining turns as JSONL"
    )
    args = parser.parse_args()
    if not 1 <= args.workers <= 64:
        parser.error("choose 1 to 64 workers")
    if args.resume and (args.output is not None or args.tick is not None):
        parser.error("--resume uses the saved boundary")
    if args.write and not args.resume:
        parser.error("--write requires --resume")
    try:
        if args.resume:
            with ExitStack() as stack:
                out = (
                    stack.enter_context(args.write.open("xb"))
                    if args.write
                    else sys.stdout.buffer
                )
                out.writelines(resume(args.resume, args.workers))
            return 0
        cases = (
            (from_trace(args.trace),)
            if args.trace
            else suite(42 if args.seed is None else args.seed)
        )
        cut = args.tick if args.tick is not None else 30
        if not 0 <= cut < RUN_LENGTH:
            parser.error("--tick must be between 0 and 59")
        with ExitStack() as stack:
            root = args.output
            if root is None:
                root = Path(stack.enter_context(TemporaryDirectory()))
            else:
                root.mkdir(parents=True, exist_ok=False)
            results = [
                verify(case, cut, args.workers, root / f"case-{i}")
                for i, case in enumerate(cases, 1)
            ]
            summary = {
                "cases": results,
                "identical": all(r["first_difference"] is None for r in results),
            }
            report = json_bytes(summary) + b"\n"
            (root / "summary.json").write_bytes(report)
            sys.stdout.buffer.write(report)
            return 0 if summary["identical"] else 1
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
