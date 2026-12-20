"""External reference and desktop adapter for the standalone Rust case reader."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fixture_format import CASES, FIXTURES
from fixture_lab import generate
from scaling_study import save_mismatch
from sim_identity import json_bytes
from traffic import City
from traffic_checkpoint import topology

ROOT = Path(__file__).resolve().parents[2]
WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def build():
    """Use Cargo's artifact name even with an overridden target directory."""
    result = subprocess.run(
        [
            "cargo",
            "build",
            "--release",
            "--frozen",
            "-p",
            "traffic-case",
            "--message-format=json",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        creationflags=WINDOW,
    )
    for line in result.stdout.splitlines():
        entry = json.loads(line)
        if entry.get("executable") and entry["target"]["name"] == "traffic-case":
            return Path(entry["executable"])
    raise RuntimeError("Missing release executable")


def reference(doc):
    """Project an accepted Python case at time zero without admitting demand."""
    body = doc["body"]
    inputs = body["inputs"]
    requests = inputs.get("requests") or body["creation"]["requests"]
    commands = inputs.get("commands", [])
    built = []
    city = City(doc["seed"], interactive=True)
    for command in commands:
        if command["after_tick"] == 0:
            stage = (
                command["build"]
                if "build" in command
                else command["action"].removeprefix("build_")
            )
            if not city.build(stage):
                raise ValueError("Failed to build initial road")
            built.append(stage)
    segments = topology(city) if built else body["paths"].get("segments", [])
    return {
        "schema": "citiesspire.case-initial.v1",
        "case": doc["case"],
        "seed": doc["seed"],
        "world": body["creation"]["world"],
        "model": inputs["model"],
        "units": body["units"],
        "requests": requests,
        "initial": {
            "tick": city.tick,
            "substep": 0,
            "phase": "before_admission",
            "active": [],
            "waiting": list(city.waiting),
            "completed": [],
            "due_slots": [
                r["slot"]
                for r in requests
                if r["created_tick"] == 0 and r["created_substep"] == 0
            ],
            "built": built,
            "segments": segments,
            "roads": body["creation"].get("roads", {}),
            "pending_commands": [c for c in commands if c["after_tick"] != 0],
        },
    }


def expected_bytes(case):
    return json_bytes(reference(generate(case))) + b"\n"


def corrupt(case):
    doc = generate(case)
    requests = (
        doc["body"]["inputs"].get("requests") or doc["body"]["creation"]["requests"]
    )
    requests[0]["id"] = requests[1]["id"]
    return json_bytes(doc) + b"\n"


class Study:
    def __init__(self, executable=None, *, directory=None):
        self.executable = build() if executable is None else Path(executable).resolve()
        self.directory = directory

    def invoke(self, path):
        return subprocess.run(
            [self.executable, path],
            check=False,
            capture_output=True,
            creationflags=WINDOW,
            env={
                k: v
                for k, v in os.environ.items()
                if not k.upper().startswith("PYTHON")
            },
            timeout=30,
        )

    def inspect(self, case):
        if case not in CASES:
            raise ValueError("Unknown case")
        result = self.invoke(FIXTURES / f"{case}.json")
        result.check_returncode()
        expected = expected_bytes(case)
        actual = result.stdout
        mismatch = (
            None
            if expected == actual
            else save_mismatch(expected, actual, 0, root=self.directory)
        )
        native = json.loads(actual)
        original = json.loads(expected)
        ids = [v["id"] for v in original["requests"]]
        received = [v["id"] for v in native["requests"]]
        return dict(
            native,
            matched=sum(a == b for a, b in zip(ids, received, strict=False)),
            total=max(len(ids), len(received)),
            state_matched=json_bytes(original["initial"])
            == json_bytes(native["initial"]),
            passed=mismatch is None,
            first_difference=mismatch,
            bytes=len(actual),
        )

    def reject(self, case):
        if case not in CASES:
            raise ValueError("Unknown case")
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory, "changed.json")
            copy.write_bytes(corrupt(case))
            result = self.invoke(copy)
        return (
            result.returncode == 1
            and not result.stdout
            and (
                b"Unexpected change to fixed v1 inputs" in result.stderr
                or b"Identity mismatch" in result.stderr
            )
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reference", choices=CASES, help="Emit the Python reference only"
    )
    args = parser.parse_args()
    if args.reference:
        sys.stdout.buffer.write(expected_bytes(args.reference))
        return
    study = Study()
    summary = {}
    for case in CASES:
        report = study.inspect(case)
        summary[case] = {
            k: report[k]
            for k in (
                "matched",
                "total",
                "state_matched",
                "passed",
                "bytes",
                "first_difference",
            )
        }
        summary[case]["rejected"] = study.reject(case)
    print(json.dumps(summary, indent=2))
    if not all(r["passed"] and r["rejected"] for r in summary.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
