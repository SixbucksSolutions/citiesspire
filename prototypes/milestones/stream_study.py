"""Run native bounded comparisons. Load only the manifest and selected turns."""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from intake_study import WINDOW, build
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import json_bytes, parse_id
from state_study import windows_peak
from trace_ids import new_run_id

WAVE = 480
MODES = ("short", "double", "delayed")
MAX_ROW = 256 * 1024


def plan(seed, waves, late=False):
    if type(seed) is not int or abs(seed) >= 2**53:
        raise ValueError("Expected an exactly representable seed")
    if type(waves) is not int or not 1 <= waves <= 4096 or type(late) is not bool:
        raise ValueError("Invalid number of waves or gate override")
    return {
        "model": "stream-replay-v1",
        "seed": seed,
        "waves": waves,
        "gate": {
            "direction": "east",
            "wave": waves - 1,
            "open_step": 231 if late else 230,
        },
    }


def save(path, record):
    with path.open("xb") as f:
        f.write(json_bytes(record) + b"\n")


def bounded(path, limit):
    with Path(path).open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized replay evidence")
    return data


def run(exe, left, right, output):
    """One fresh process contains both simulations and the comparison.
    Only its compact result uses stdout. Full turn output uses --stream instead.
    """
    start = perf_counter_ns()
    with subprocess.Popen(
        [exe, left, "--replay", right, output],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=WINDOW,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise RuntimeError("Native comparison timed out") from None
        elapsed = perf_counter_ns() - start
        if not stdout or len(stdout) > 1_048_576 or process.returncode not in (0, 1):
            raise RuntimeError(
                "Replay failed: " + stderr.decode(errors="replace")[:260]
            )
        result = json.loads(stdout)
        peak = (
            windows_peak(int(process._handle))  # pyright: ignore[reportAttributeAccessIssue]
            if sys.platform == "win32"
            else result.pop("peak_bytes", None)
        )
        if process.returncode != int(not result["comparison"]["passed"]):
            raise RuntimeError("Native replay failed to finish")
    manifest = json.loads(bounded(output / "manifest.json", 1_048_576))
    if (
        manifest
        != {k: v for k, v in result.items() if k not in ("preview_bytes", "cost_ns")}
        or manifest["schema"] != "citiesspire.stream-manifest.v1"
    ):
        raise ValueError("Incomplete native manifest")
    return {**result, "peak_bytes": peak, "elapsed_ns": elapsed}


def positions(waves):
    gate = (waves - 1) * WAVE + 230
    return {
        "start": 0,
        "queue": 158,
        "halfway": waves * WAVE // 2,
        "before": gate - 1,
        "gate": gate,
        "after": gate + 1,
        "reserve": gate + 76,
        "release": gate + 123,
        "final": waves * WAVE - 1,
    }


class Case:
    """The reference preview is bounded even when the native turn stream is long."""

    def __init__(self, exe, root, mode, left, right, reference, other):
        self.mode = mode
        self.folder = root / mode
        self.report = report = run(exe, left, right, self.folder)
        if report["reference"] != {"plan": reference, "workers": 1} or report[
            "candidate"
        ] != {"plan": other, "workers": 2}:
            raise ValueError("Replay commands differ from requested inputs")
        self.waves = reference["waves"]
        self.result = result = report["comparison"]
        self.first = result["first"]
        self.rows = {}
        self.pair = None
        self.holds = positions(self.waves)
        last = self.holds["gate"] if mode == "delayed" else self.holds["final"]
        self.holds = {
            k: v for k, v in sorted(self.holds.items(), key=lambda p: p[1]) if v <= last
        }
        if (
            result["total"] != self.waves * WAVE
            or result["matched"] != (last if mode == "delayed" else last + 1)
            or result["passed"] != (mode != "delayed")
            or bool(self.first) != (mode == "delayed")
        ):
            raise ValueError(f"Unexpected {mode} comparison. See {self.folder}")
        preview = bounded(self.folder / "preview.jsonl", 9 * MAX_ROW)
        lines = preview.splitlines(keepends=True)
        if len(lines) != len(self.holds) or len(lines) != report["preview_rows"]:
            raise ValueError("Incomplete preview")
        for step, line in zip(self.holds.values(), lines, strict=True):
            row = json.loads(line)
            if (
                row["tick"] != step
                or row["state"]["sample"]["step"] != step
                or json_bytes(row) + b"\n" != line
            ):
                raise ValueError("Noncanonical preview")
            self.rows[step] = row
        if self.first:
            evidence = Path(self.first["evidence"])
            if (
                evidence.parent.resolve() != self.folder.resolve()
                or self.first["tick"] != last
            ):
                raise ValueError("Unexpected first-difference evidence")
            raw = tuple(
                bounded(evidence / (side + ".jsonl"), MAX_ROW)
                for side in ("expected", "actual")
            )
            self.pair = pair = tuple(json.loads(data) for data in raw)
            if (
                raw[0] != lines[-1]
                or pair[1]["tick"] != last
                or raw[0] == raw[1]
                or not self.first["vehicle_ids"]
            ):
                raise ValueError("First difference does not identify a changed vehicle")
            for identity in self.first["vehicle_ids"]:
                parse_id(identity, "vehicle")
            self.rows[last] = pair[1]
        self.end = last


class Study:
    """An immutable pair of matched lengths and one delayed-gate control."""

    def __init__(self, seed=42, *, waves=16, directory=None, executable=None):
        if type(waves) is not int or not 1 <= waves <= 2048:
            raise ValueError("Base waves must be 1 through 2048")
        self.seed = seed
        self.plans = {
            key: plan(seed, waves if key == "short" else 2 * waves, key == "delayed")
            for key in MODES
        }
        self.exe = executable if executable is not None else build()
        self.root = (
            Path(directory)
            if directory is not None
            else default_directory().parent / "stream-replay"
        ) / new_run_id()
        self.root.mkdir(parents=True)
        self.files = {}
        for key, doc in self.plans.items():
            self.files[key] = self.root / (key + ".json")
            save(self.files[key], doc)
        self.cases = {key: self.execute(key, self.root) for key in MODES}
        with Path(self.exe).open("rb") as binary:
            fingerprint = hashlib.file_digest(binary, "sha256").hexdigest()
        self.summary = {
            "model": "stream-replay-v1",
            "seed": seed,
            "engine_sha256": fingerprint,
            "platform": platform.platform(),
            "peak_metric": "process peak working set"
            if sys.platform == "win32"
            else "VmHWM",
            "cases": {key: c.report for key, c in self.cases.items()},
        }
        save(self.root / "study.json", self.summary)
        self.select("short")

    def execute(self, mode, root):
        base = "short" if mode == "short" else "double"
        return Case(
            self.exe,
            root,
            mode,
            self.files[base],
            self.files[mode],
            self.plans[base],
            self.plans[mode],
        )

    def select(self, mode):
        if type(mode) is not str or mode not in self.cases:
            raise ValueError("Unknown stream selection")
        self.current = self.cases[mode]
        self.holds = self.current.holds
        self.end = self.current.end

    def setup(self):
        return self.current.rows[0]["setup"]

    def sample(self, step):
        return self.current.rows[step]["state"]["sample"]

    def payload(self, step):
        c = self.current
        s = self.sample(step)
        return {
            "mode": c.mode,
            "phase": next(k for k, v in self.holds.items() if v == step),
            "waves": c.waves,
            "wave": s["wave"],
            "local_step": s["local_step"],
            "open": s["east"]["gate_open"],
            "queued": s["east"]["counts"]["queued"],
            "kept": len(self.holds),
            **{
                key + "_kib": case.report["peak_bytes"] // 1024
                for key, case in self.cases.items()
                if key in ("short", "double") and case.report["peak_bytes"]
            },
            "detected": bool(c.first and step == c.end),
            "changed": len(c.first["vehicle_ids"]) if c.first and step == c.end else 0,
            **{k: c.result[k] for k in ("passed", "matched", "total")},
        }

    def verify(self, path):
        """Regenerate both worker streams. Also verify the sparse window file."""
        c = self.current
        with TemporaryDirectory() as temp:
            fresh = self.execute(c.mode, Path(temp))
            if fresh.result["bytes"] != c.result["bytes"] or fresh.pair != c.pair:
                raise ValueError("Replay outcome changed")
            expected = (json_bytes(row) + b"\n" for row in fresh.rows.values())
            with Path(path).open("rb") as saved:
                proof = compare(
                    expected,
                    iter(lambda: saved.readline(MAX_ROW + 1), b""),
                    directory=self.root,
                )
            if not proof["passed"]:
                return {**proof, "preview_error": True}
            return {**c.result, "reproduced": True, "preview_matches": proof["matched"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--waves", type=int, default=16)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--check", type=Path, help="Saved window checkpoint turns")
    parser.add_argument("--mode", choices=MODES, default="short")
    args = parser.parse_args()
    study = Study(args.seed, waves=args.waves, directory=args.directory)
    report = {**study.summary, "directory": str(study.root)}
    ok = True
    if args.check:
        study.select(args.mode)
        check = study.verify(args.check)
        report["recording"] = check
        ok = check.get("reproduced", False)
    print(json.dumps(report, allow_nan=False, indent=2))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
