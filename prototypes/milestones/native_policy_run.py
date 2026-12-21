"""Measure the four independent Rust runs, then audit their saved results."""

import argparse
import json
import subprocess
from pathlib import Path

from intake_study import build
from native_policy_reference import check
from native_scaling_host import host, invoke
from sim_identity import json_bytes


def record(root, slot):
    if not 0 < slot < 117000 or slot % 2 == 0:
        raise ValueError("Select an odd westbound slot between 1 and 116999")
    exe = build()
    root.mkdir()
    machine = host()
    for mode in ("mixed", "toggle", "mandatory", "all"):
        folder = root / mode
        print(f"Running {mode} with 1 and 2 workers", flush=True)
        try:
            report, peak, elapsed = invoke(
                [exe, "--policy-day", mode, folder, str(slot)]
            )
            if not report["passed"] or report != json.loads(
                (folder / "summary.json").read_bytes()
            ):
                raise ValueError("Incomplete report")
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError(
                f"{mode} failed. Full comparison unavailable. {exc}"
            ) from exc
        with (folder / "host.json").open("x", encoding="utf8") as output:
            json.dump(
                {"host": machine, "peak_bytes": peak, "process_ns": elapsed}, output
            )
        print(
            f"Matched {report['steps']:,} movements in {elapsed / 1e9:.2f} s",
            flush=True,
        )
    print("Checking the four recordings against the matched demand", flush=True)
    audit = check(root)
    with (root / "audit.json").open("xb") as output:
        output.write(json_bytes(audit) + b"\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path, help="New directory for four complete recordings")
    p.add_argument("--slot", type=int, default=11753, help="Odd westbound request slot")
    args = p.parse_args()
    try:
        record(args.root, args.slot)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print(f"Audited four full days for westbound slot {args.slot}.")


if __name__ == "__main__":
    main()
