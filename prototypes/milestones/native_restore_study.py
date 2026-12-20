"""Inspect native recovery evidence. Rust owns the save, motion and byte check."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from intake_study import WINDOW, build
from native_corridor_study import vehicle
from run_trace import default_directory
from sim_identity import json_bytes
from trace_ids import new_run_id

AFTER = 418
FIRST = AFTER + 1
GATE = 980
END = 1134
STOPS = {
    "Checkpoint": AFTER,
    "Resume": FIRST,
    "Clear W4": 458,
    "Before": GATE - 1,
    "Gate": GATE,
    "Final": END,
}


def checkpoint_path(path):
    return Path(path).with_suffix(".checkpoint.json")


def command(exe, *args, output=None):
    return subprocess.run(
        [exe, *args],
        stdin=subprocess.DEVNULL,
        stdout=output if output is not None else subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=60,
        creationflags=WINDOW,
        check=False,
    )


def compare(exe, full, candidate, start, root):
    result = command(
        exe, "--compare-suffix", full, candidate, str(start), str(END), root
    )
    if result.returncode not in (0, 1) or not result.stdout:
        raise RuntimeError("Rust comparison failed to produce evidence")
    report = json.loads(result.stdout)
    if report != json.loads((root / "summary.json").read_bytes()) or report[
        "passed"
    ] != (result.returncode == 0):
        raise ValueError("Inconsistent comparison result")
    return report


class Study:
    event = "native_corridor_frame"
    seed = 42
    end = END
    holds = STOPS

    def __init__(self, *, executable=None, directory=None, export=None):
        self.exe = executable or build()
        self.directory = (
            Path(directory)
            if directory is not None
            else default_directory().parent / "native-restore-differences"
        )
        self.mode = "clean"
        self.slot = 101
        with TemporaryDirectory() as tmp:
            root = Path(export) if export is not None else Path(tmp) / "trial"
            run = command(self.exe, "--restore-check", root)
            if run.returncode:
                raise RuntimeError(
                    "Native recovery did not pass. Run traffic-case --restore-check with a new directory for evidence."
                )
            report = json.loads(run.stdout)
            if (
                report != json.loads((root / "summary.json").read_bytes())
                or not report["passed"]
            ):
                raise ValueError("Invalid native recovery result")
            self.clean = report["clean"]
            self.difference = report["delayed"]["first"]
            self.checkpoint = (root / "checkpoint.json").read_bytes()
            self.saved = json.loads(self.checkpoint)["state"]
            self.changed = self.difference["tick"]
            if (self.saved["after"], report["first"], report["end"], self.changed) != (
                AFTER,
                FIRST,
                END,
                GATE,
            ):
                raise ValueError("Unknown native recovery case")
            # Only the prefix comes from the uninterrupted run. All later
            # clean observations are the new process's actual emitted turns.
            with (root / "uninterrupted.jsonl").open("rb") as full:
                prefix = [json.loads(next(full)) for _ in range(FIRST)]
            config = prefix[0]["setup"]
            self.frames = [turn["state"]["sample"] for turn in prefix]
            with (root / "resumed.jsonl").open("rb") as suffix:
                self.frames.extend(json.loads(row)["state"]["sample"] for row in suffix)
            evidence = Path(self.difference.pop("evidence"))
            self.late = json.loads((evidence / "actual.jsonl").read_bytes())["state"][
                "sample"
            ]
            expected = json.loads((evidence / "expected.jsonl").read_bytes())["state"][
                "sample"
            ]
            if (
                len(self.frames) != END + 1
                or self.frames[GATE] != expected
                or self.late["step"] != GATE
            ):
                raise ValueError("Wrong first difference")
        self.configs = {"clean": config, "delayed": config}
        self.trips = {v["slot"]: v for v in config["demand"]}
        if self.saved["demand"] != config["demand"]:
            raise ValueError("Changed citizen or vehicle manifest")
        truck = vehicle(self.frames[AFTER], 101)
        saved = next(c for c in self.saved["claims"] if c["slot"] == 101)
        if (
            not truck
            or len(saved["held"]) != 4
            or saved["held"] != truck["held"]
            or truck["id"] != saved["id"]
        ):
            raise ValueError("Checkpoint does not cover the truck weave")

    def setup(self):
        return deepcopy(self.configs["clean"])

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= END:
            raise ValueError("Invalid movement step")
        return deepcopy(self.frames[step])

    def display(self, step):
        return (
            self.late if self.mode == "delayed" and step == GATE else self.frames[step]
        )

    def payload(self, step):
        frame = self.display(step)
        late = self.mode == "delayed" and step == GATE
        pose = vehicle(frame, 101)
        phase = next(
            (k.lower().replace(" ", "_") for k, n in STOPS.items() if n == step),
            "motion",
        )
        return {
            "phase": "difference" if late else phase,
            "delayed": late,
            "slot": self.slot,
            "truck_claims": len(pose["held"]) if pose else 0,
            "completed": frame["counts"]["completed"],
            "queued": frame["counts"]["queued"],
            "gate_open": frame["receiver"]["open"],
            "after": AFTER,
            "first": FIRST,
            "branch_matched": self.changed - FIRST if late else self.clean["matched"],
            "branch_total": self.clean["total"],
            "branch_passed": not late,
            "detected": late,
        }

    def verify(self, path):
        """Verify the displayed run and restore again from its own saved file."""
        path = Path(path)
        saved = checkpoint_path(path)
        with TemporaryDirectory() as tmp:
            temp = Path(tmp)
            full = temp / "full.jsonl"
            with full.open("xb") as out:
                command(
                    self.exe, "--corridor", "held", "2", output=out
                ).check_returncode()
            result = compare(self.exe, full, path, 0, temp / "all")
            if result["passed"]:
                suffix = temp / "suffix.jsonl"
                with suffix.open("xb") as out:
                    command(
                        self.exe, "--resume-corridor", saved, output=out
                    ).check_returncode()
                result = compare(self.exe, path, suffix, FIRST, temp / "suffix")
                if result["passed"] and saved.read_bytes() != self.checkpoint:
                    raise ValueError("Saved checkpoint was replaced")
            if not result["passed"]:
                original = Path(result["first"]["evidence"])
                dest = self.directory / new_run_id()
                dest.mkdir(parents=True)
                for name in ("actual.jsonl", "expected.jsonl"):
                    (dest / name).write_bytes((original / name).read_bytes())
                result["first"]["evidence"] = str(dest)
                (dest / "summary.json").write_bytes(json_bytes(result) + b"\n")
            return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export", type=Path, help="Keep native evidence in a new directory"
    )
    parser.add_argument(
        "--check", type=Path, help="Verify a window's turns and sibling checkpoint"
    )
    args = parser.parse_args()
    s = Study(export=args.export)
    report = {
        "clean": s.clean,
        "checkpoint_bytes": len(s.checkpoint),
        "first_changed": s.difference,
    }
    if args.check:
        report["recording"] = s.verify(args.check)
    print(json.dumps(report, indent=2))
    if args.check and not report["recording"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
