"""Read the Rust worker experiment and check it against the #0076 reference."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from busy_flow import POLICIES, TRANSFER, Run
from intake_study import WINDOW, build
from native_handoff_audit import ReservationMismatch, audit
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import json_bytes


def execute(exe, root, seed):
    """One native process owns admission, both worker phases and comparison."""
    run = subprocess.run(
        [exe, "--handoff-check", root, "--seed", str(seed)],
        capture_output=True,
        check=False,
        timeout=120,
        creationflags=WINDOW,
    )
    if run.returncode and not run.stdout:
        raise RuntimeError(
            "Native handoff failed: " + run.stderr.decode(errors="replace")[:220]
        )
    result = json.loads(run.stdout)
    if (
        result != json.loads((root / "summary.json").read_bytes())
        or result["seed"] != seed
        or result["scenario"] != "busy_merge"
        or run.returncode != int(not result["passed"])
    ):
        raise ValueError("Inconsistent native handoff evidence")
    return result


def receipts(frame):
    return {row["slot"]: row for row in frame["receipts"]}


def selected(frame, slot):
    rows = receipts(frame)
    row = rows.get(slot)
    return {
        "owner": row["owner"] if row and row["owner"] is not None else -1,
        "executor": row["executor"] if row else -1,
        "held": sum(1 << n for n in row["lanes"])
        if row and row["owner"] is not None
        else 0,
        "a": sum(r["owner"] == 0 for r in rows.values()),
        "b": sum(r["owner"] == 1 for r in rows.values()),
    }


class Study:
    event = "busy_frame"

    def __init__(self, seed=42, *, directory=None, executable=None, export=None):
        if type(seed) is not int or abs(seed) >= 2**53:
            raise ValueError("Expected portable integer seed")
        self.seed = seed
        self.exe = executable if executable is not None else build()
        self.directory = (
            Path(directory)
            if directory is not None
            else default_directory().parent / "native-handoff-differences"
        )
        self.traffic = {}
        self.logs = {}
        self.audits = {}
        with TemporaryDirectory() as scratch:
            root = Path(export) if export is not None else Path(scratch) / "runs"
            self.report = execute(self.exe, root, seed)
            reference = Run("one", seed, benchmark=False)
            expected = list(reference.turns())
            for policy in POLICIES:
                actual = (
                    (root / f"{policy}.jsonl").read_bytes().splitlines(keepends=True)
                )
                proof = compare(expected, actual, directory=self.directory)
                if not proof["passed"]:
                    raise ValueError(
                        f"{policy} differs from Python at {proof['first']}"
                    )
                records = [json.loads(line) for line in actual]
                sidecar = json.loads((root / f"{policy}.audit.json").read_bytes())
                checked = audit(policy, records, sidecar, reference=reference)
                native = self.report["runs"][policy]
                if (
                    native["workers"] != sidecar["workers"]
                    or native["metrics"] != sidecar["metrics"]
                    or native["transfers"] != len(checked["transfers"])
                    or native["moved_at_239"] != checked["moved_slots"]
                    or native["claims"] != checked["claims"]
                    or native["completed"] != checked["completed"]
                ):
                    raise ValueError(
                        f"{policy} worker summary disagrees with independent audit"
                    )
                self.audits[policy] = checked
                self.traffic[policy] = records
                self.logs[policy] = sidecar
        self.end = len(expected) - 1
        self.layout = self.setup()["layout"]
        checks = self.report["comparisons"]
        if (
            not self.report["passed"]
            or set(checks) != {"fixed", "shifted"}
            or any(
                not p["passed"]
                or p["matched"] != len(expected)
                or p["total"] != len(expected)
                for p in checks.values()
            )
        ):
            raise ValueError("Incomplete native schedule comparison")
        self.result = {"passed": True, "matched": len(expected), "total": len(expected)}
        self.fault = None
        self.select(0)

    def setup(self):
        return deepcopy(self.traffic["shifted"][0]["setup"])

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside the native handoff recording")
        return deepcopy(self.traffic["shifted"][step]["state"]["sample"])

    def frame(self, policy, step):
        return self.logs[policy]["frames"][step]

    def select(self, slot):
        if type(slot) is not int or slot not in (0, 3):
            raise ValueError("Select car 0 or 3")
        self.slot = slot
        self.focus_id = self.traffic["shifted"][0]["setup"]["demand"][slot]["id"]
        rows = self.traffic["shifted"]
        events = {
            e["event"]: r["tick"]
            for r in rows
            for e in r["state"]["sample"]["events"]
            if e["slot"] == slot
        }
        self.holds = {
            "peak": max(
                rows, key=lambda row: row["state"]["sample"]["counts"]["queued"]
            )["tick"],
            "reserve": events["start"],
            "before": TRANSFER - 1,
            "transfer": TRANSFER,
            "receive": TRANSFER + 1,
            "release": events["finish"],
            "exit": events["complete"],
            "final": self.end,
        }

    def payload(self, step):
        frame = self.frame("shifted", step)
        a = selected(self.frame("fixed", step), self.slot)
        b = selected(frame, self.slot)
        counts = self.traffic["shifted"][step]["state"]["sample"]["counts"]
        changes = self.audits["shifted"]["transfers"]
        return {
            "phase": next(
                (k for k, t in self.holds.items() if step == t),
                "motion" if step else "start",
            ),
            "slot": self.slot,
            "boundary": int(frame["boundary"]),
            "owner": b["owner"],
            "executor": b["executor"],
            "held": b["held"],
            "load_a": b["a"],
            "load_b": b["b"],
            **{"fixed_" + k: v for k, v in a.items()},
            "crossings": sum(t <= step for t, _ in changes),
            "moved": sum(t == step for t, _ in changes),
            **{k: counts[k] for k in ("completed", "requested", "queued", "offmap")},
            "fault": self.fault is not None,
            **self.result,
        }

    def verify(self, path):
        fresh = Study(self.seed, directory=self.directory, executable=self.exe)
        for policy in POLICIES:
            if fresh.logs[policy]["frames"] != self.logs[policy]["frames"]:
                raise ValueError(f"Worker receipts changed on {policy} replay")
        expected = (json_bytes(row) + b"\n" for row in fresh.traffic["one"])
        with Path(path).open("rb") as saved:
            return compare(expected, saved, directory=self.directory)

    def lost_claim(self):
        """Damage only a copy of the commit receipt. Traffic stays byte-identical."""
        log = self.logs["shifted"]
        frames = list(log["frames"])
        frames[TRANSFER] = deepcopy(frames[TRANSFER])
        row = receipts(frames[TRANSFER])[self.slot]
        original = row["lanes"]
        row["lanes"] = original[1:]
        try:
            audit("shifted", self.traffic["shifted"], {**log, "frames": frames})
        except ReservationMismatch as err:
            if (err.step, err.slot) != (TRANSFER, self.slot):
                raise
            return {
                "step": TRANSFER,
                "slot": self.slot,
                "expected": original,
                "observed": row["lanes"],
            }
        raise ValueError("Lost reservation was not detected")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--export", type=Path, help="New directory for all three native histories"
    )
    parser.add_argument("--check", type=Path, help="Check a saved window turns file")
    parser.add_argument(
        "--inject", action="store_true", help="Remove a live claim from a receipt copy"
    )
    args = parser.parse_args()
    study = Study(args.seed, export=args.export)
    result = {**study.report, "python": study.result, "holds": study.holds}
    if args.inject:
        result["test_copy"] = study.lost_claim()
    if args.check:
        result["recording"] = study.verify(args.check)
        result["passed"] &= result["recording"]["passed"]
    print(json.dumps(result, allow_nan=False, indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
