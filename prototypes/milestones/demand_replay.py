"""Recompute the documented trip experiment without importing a GUI."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from demand_study import CASES, DemandRun, Study
from run_trace import SCHEMA, default_directory
from scaling_study import save_mismatch
from sim_identity import json_bytes
from trace_ids import new_run_id, new_session_id
from turn_export import TurnStream


def headless_turns(run):
    """Serialize independently from playback using the shared turn contract."""
    stream = TurnStream()
    identity = {
        "schema": SCHEMA,
        "seed": run.seed,
        "session_id": new_session_id(),
        "run_id": new_run_id(),
        "demo": False,
    }
    stream.consume({**identity, "event": "run_start", "tick": 0, **run.setup})
    for frame in run.result.frames:
        row = stream.consume(
            {
                **identity,
                "event": "demand_frame",
                "tick": frame["tick"],
                "sample": frame,
            }
        )
        yield json_bytes(row) + b"\n"


def verify(path, *, evidence=None):
    """A completed turn file pins its inputs in record zero. Never take runtime
    state from a saved output as the starting state for the second simulation.
    """
    with Path(path).open("rb") as actual:
        first = json.loads(actual.readline())
        if (
            not isinstance(first, dict)
            or first.get("scenario") != "trip_demand"
            or type(first.get("seed")) is not int
            or not isinstance(first.get("setup"), dict)
        ):
            raise ValueError("Choose a trip demand turn file")
        seed = first["seed"]
        case = first["setup"].get("case")
        if case not in CASES:
            raise ValueError("Unknown recorded layout")
        # Stock layouts are completely specified by seed and site choice.
        # Comparing record zero also verifies the regenerated network, signal
        # plan, windows, site catalog and every input request.
        run = DemandRun(seed, case)
        actual.seek(0)
        matched = 0
        difference = None
        for i, expected in enumerate(headless_turns(run)):
            observed = actual.readline()
            if expected != observed:
                difference = (expected, observed, i)
                break
            matched += 1
        if difference is None and (extra := actual.readline()):
            difference = (b"", extra, matched)
    proof = {
        "case": case,
        "seed": seed,
        "matched": matched,
        "expected": run.end + 1,
        "identical": difference is None,
    }
    if difference is not None:
        root = (
            evidence
            if evidence is not None
            else default_directory().parent / "demand-differences"
        )
        proof["first_difference"] = save_mismatch(*difference, root=root)
    else:
        proof["measures"] = run.summary()
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--verify", type=Path, help="Verify a completed file from traces/turns"
    )
    group.add_argument(
        "--check",
        action="store_true",
        help="Run the playback controller and independently repeat all cases",
    )
    args = parser.parse_args()
    try:
        if args.verify:
            result = verify(args.verify)
        else:
            study = Study(args.seed)
            result = study.summary()
            if args.check:
                from demand_playback import DemandPlayback

                with tempfile.TemporaryDirectory() as td:
                    player = DemandPlayback(study, td)
                    proofs = []
                    try:
                        for case in CASES:
                            if player.run.case != case:
                                player.start(case)
                            player.seek(player.run.end)
                            if (
                                player.trace.turn_error
                                or player.trace.error
                                or not player.trace.turn_path
                            ):
                                raise RuntimeError(
                                    "The playback trace was not fully recorded"
                                )
                            proofs.append(verify(player.trace.turn_path))
                            if not proofs[-1]["identical"]:
                                break
                    finally:
                        player.finish("window_close")
                    result["checks"] = proofs
                    result["identical"] = len(proofs) == len(CASES) and all(
                        p["identical"] for p in proofs
                    )
        sys.stdout.buffer.write(json_bytes(result) + b"\n")
        return 0 if result.get("identical", True) else 1
    except (ValueError, OSError, RuntimeError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    raise SystemExit(main())
