"""Compare two native receiver runs and replay their synchronized recording."""

import argparse
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from fixture_format import FIXTURES, SEED
from intake_study import WINDOW, build
from native_queue_study import compare
from run_trace import default_directory
from sim_identity import json_bytes
from spillback_reference import reference
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream

MODES = ("open", "held")


def native(exe, mode):
    return subprocess.run(
        [exe, FIXTURES / "merge.json", "--spillback", mode],
        capture_output=True,
        check=True,
        timeout=60,
        creationflags=WINDOW,
    ).stdout.splitlines(keepends=True)


def pair_setup(first, second):
    """Keep both authored gate commands. Reject any other difference in inputs."""
    a, b = deepcopy(first), deepcopy(second)
    variants = {}
    for mode, setup in zip(MODES, (a, b), strict=True):
        variants[mode] = {
            "duration": setup.pop("duration"),
            "release": setup["inputs"]["receiver"].pop("release"),
        }
    if a != b:
        raise ValueError("Spillback comparisons require identical traffic and geometry")
    return {
        **a,
        "scenario": "exit_spillback",
        "variants": variants,
        "duration": max(v["duration"] for v in variants.values()),
    }


def stops(rows):
    """Observe actual occupancy, stopped vehicles and rear clearance."""
    holds = {}
    for row in rows:
        r = row["receiver"]
        step = row["step"]
        if any(v["segment"] == "deck" for v in row["vehicles"]):
            holds.setdefault("deck", step)
        if not r["free"]:
            holds.setdefault("full", step)
        if r["leader"] is not None:
            holds.setdefault("stopped", step)
        if r["open"]:
            holds.setdefault("release", step)
            if r["cleared"]:
                holds.setdefault("space", step)
        if r["entered"]:
            holds["last_entry"] = step
    holds["peak_queue"] = max(rows, key=lambda s: s["receiver"]["deck_queue"])["step"]
    holds["final"] = rows[-1]["step"]
    return dict(sorted(holds.items(), key=lambda entry: entry[1]))


def ledger(rows):
    trips = rows[-1]["outcomes"]
    return {
        "completed": rows[-1]["counts"]["completed"],
        "unfinished": rows[-1]["counts"]["unfinished"],
        "travel": sum(t["travel"] for t in trips),
        "waiting": rows[-1]["counts"]["waiting"],
        "end": rows[-1]["step"],
        "peak_queue": max(s["receiver"]["deck_queue"] for s in rows),
    }


class Study:
    """Only the native outputs supply vehicles, checkpoint times and measurements."""

    seed = SEED
    event = "spillback_frame"

    def __init__(self, *, executable=None, directory=None):
        self.exe = build() if executable is None else executable
        self.directory = (
            directory or default_directory().parent / "spillback-differences"
        )
        self.rows = {}
        self.checks = {}
        setups = []
        for mode in MODES:
            lines = native(self.exe, mode)
            proof = compare(reference(mode), lines, directory=self.directory)
            if not proof["passed"]:
                raise ValueError(f"Native {mode} exit differs at {proof['first']}")
            self.checks[mode] = proof
            setups.append(json.loads(lines[0])["setup"])
            rows = [json.loads(line)["state"]["sample"] for line in lines]
            if rows[-1]["counts"]["unfinished"] or not all(
                rows[-1]["summary"]["checks"].values()
            ):
                raise ValueError(f"Incomplete or unsafe exit run ({mode})")
            self.rows[mode] = rows
        self.config = pair_setup(*setups)
        self.end = self.config["duration"]
        self.holds = stops(self.rows["held"])
        self.totals = {mode: ledger(self.rows[mode]) for mode in MODES}
        self.delay = self.totals["held"]["travel"] - self.totals["open"]["travel"]

    def setup(self):
        return deepcopy(self.config)

    def sample(self, step):
        # A drained arm has no further events. Never duplicate its final turn.
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Expected a recorded spillback step")
        return {
            "step": step,
            **{
                key: deepcopy(rows[step]) if step < len(rows) else None
                for key, rows in self.rows.items()
            },
        }

    def at(self, mode, step):
        """After drain show an empty road with its final totals."""
        rows = self.rows[mode]
        return rows[min(step, len(rows) - 1)]

    def payload(self, step):
        row = self.at("held", step)
        r = row["receiver"]
        phase = next(
            (k for k, v in self.holds.items() if v == step),
            "motion" if step else "start",
        )
        return {
            "phase": phase,
            "gate_open": r["open"],
            "free": r["free"],
            "used": r["used"],
            "leader": -1 if r["leader"] is None else r["leader"],
            "deck_queue": r["deck_queue"],
            "entered": len(r["entered"]),
            "cleared": len(r["cleared"]),
            "completed": row["counts"]["completed"],
            "open_completed": self.at("open", step)["counts"]["completed"],
            "unfinished": row["counts"]["unfinished"],
            "passed": all(c["passed"] for c in self.checks.values()),
            "matched": sum(c["matched"] for c in self.checks.values()),
            "total": sum(c["total"] for c in self.checks.values()),
        }

    def turns(self):
        stream = TurnStream()
        host = {
            "schema": SCHEMA,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "seed": self.seed,
            "demo": True,
        }
        stream.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            yield (
                json_bytes(
                    stream.consume(
                        dict(
                            host, event=self.event, tick=step, sample=self.sample(step)
                        )
                    )
                )
                + b"\n"
            )

    def verify(self, path):
        fresh = Study(executable=self.exe, directory=self.directory)
        with Path(path).open("rb") as recording:
            return compare(fresh.turns(), recording, directory=self.directory)

    def report(self):
        return {
            "comparisons": self.checks,
            "holds": self.holds,
            "totals": self.totals,
            "added_travel_steps": self.delay,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, help="Verify paired window turns")
    parser.add_argument("--seed", type=int, choices=(SEED,), default=SEED)
    args = parser.parse_args()
    study = Study()
    report = study.report()
    if args.check:
        report["recording"] = study.verify(args.check)
    print(json.dumps(report, indent=2, allow_nan=False))
    if args.check and not report["recording"]["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
