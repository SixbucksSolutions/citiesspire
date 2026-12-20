"""Compare integrated client replay with the same headless traffic commands."""

import argparse
import json
from copy import deepcopy
from pathlib import Path
from statistics import median

import native_leader
from client_flow import STAGES, Run, commands, decode
from diversion_flow import FOCUS, STOP_X
from diversion_flow import LENGTH as DIVERSION_LENGTH
from fixture_format import LIMIT
from loop_flow import LENGTH as MERGE_LENGTH
from loop_flow import STOP_X as MERGE_GATE
from loop_study import compare
from native_queue_study import compare as compare_bytes
from run_trace import default_directory
from sim_identity import json_bytes
from twoway_flow import LENGTH, TRUCKS, WEST_GATE


def annotate(reference, first):
    """Use the reference clock for location, even if the other file is broken."""
    if first is None:
        return None
    where = first.get("record")
    tick = where - 1 if where is not None else first["step"]
    detail = {**first}
    if 0 <= tick <= reference.end:
        sample = reference.samples[tick]
        detail.update(tick=tick, step=sample["local_step"], case=sample["case"])
    else:
        detail.pop("tick", None)
    return detail


def parity(reference, candidate, directory):
    result = compare(reference, candidate, directory)
    result["first"] = annotate(reference, result.pop("first_difference"))
    result["ids"] = len({v for group in reference.ids.values() for v in group.values()})
    result["passed"] &= reference.ids == candidate.ids
    return result


def check_records(reference, records, directory):
    result = compare_bytes(reference.turns(), records, directory=directory)
    result["first"] = annotate(reference, result["first"])
    return result


def measured(stream, repeats, directory):
    """Time equal work, alternating which implementation goes first.

    Compare every measured run to the same deterministic reference. Startup,
    presentation, storage and verification are outside the measurements.
    """
    if type(repeats) is not int or not 1 <= repeats <= 20:
        raise ValueError("Choose 1 to 20 timed pairs")
    library = native_leader.build()
    times = {"python": [], "rust": []}
    reference = None
    view = None
    proof = None
    for index in range(repeats):
        for name in ("rust", "python") if index % 2 else ("python", "rust"):
            run = Run(stream, library.lookup) if name == "rust" else Run(stream)
            times[name].append(run.times_ns)
            if reference is None:
                reference = run
                continue
            if name == "rust" and view is None:
                view = run
            result = parity(reference, run, directory)
            if proof is None or not result["passed"]:
                proof = result
            if not result["passed"]:
                raise ValueError(
                    f"Replay disagreement in {name} pair {index + 1}: {result['first']}"
                )
    if reference is None or view is None or proof is None:
        raise ValueError("No matched comparison")
    costs = {
        name: {
            stage: round(median(t[stage] for t in measurements) / 1000)
            for stage in (*STAGES, "total")
        }
        for name, measurements in times.items()
    }
    return reference, view, proof, costs


class Study:
    """Navigation cannot change the traffic inputs or committed states."""

    def __init__(self, seed=42, *, stream=None, directory=None, repeats=2):
        self.stream = commands(seed) if stream is None else stream
        self.seed = decode(self.stream)["seed"]
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "client-differences"
        )
        self.repeats = repeats
        self.reference, self.view, self.result, self.costs = measured(
            self.stream, repeats, self.directory
        )
        self.end = self.view.end
        self.holds = self.view.holds.copy()

    def setup(self):
        return deepcopy(self.view.setup)

    def sample(self, step):
        return self.view.sample(step)

    def payload(self, step):
        sample = self.sample(step)
        return {
            "phase": next(
                (k for k, v in self.holds.items() if step == v),
                "start" if step == 0 else "motion",
            ),
            "case": sample["case"],
            "local_step": sample["local_step"],
            **{
                k: self.result[k]
                for k in ("ids", "passed", "matched", "total", "queries")
            },
        }

    def scene(self, step):
        """Map the displayed sample to local road coordinates without resimulation."""
        sample = self.sample(step)
        case = sample["case"]
        f = sample["frame"]
        closed = 0
        if case == "bridge":
            length, lanes, slot = LENGTH, 5, TRUCKS["west"]
            gate = None if f["west_open"] else LENGTH - WEST_GATE
            counts = {
                k: sum(c[k] for c in f["counts"].values())
                for k in ("completed", "queued")
            }
        elif case in ("detour", "isolated"):
            length, lanes, slot = DIVERSION_LENGTH, 2, FOCUS
            gate = None if f["gate_open"] else STOP_X
            counts = f["counts"]
            closed = f["closed"]
        else:
            length, lanes, slot = MERGE_LENGTH, 3, 0
            if case == "pass":
                # A completed candidate stays empty during any remaining baseline steps.
                f = f["candidate"]
                if f is None:
                    f = {
                        "vehicles": [],
                        "closed": False,
                        "counts": {"completed": len(self.view.ids[case]), "queued": 0},
                    }
            counts = f["counts"]
            gate = MERGE_GATE if f["closed"] else None
        vehicles = f["vehicles"]
        if case != "bridge":
            for row in vehicles:
                row.update(direction="east", station=row["x"])
        return {
            "case": case,
            "local_step": sample["local_step"],
            "length": length,
            "lanes": lanes,
            "focus_slot": slot,
            "focus_id": self.view.ids[case][slot],
            "vehicles": vehicles,
            "completed": counts["completed"],
            "queued": counts["queued"],
            "unserved": counts.get("unserved", 0),
            "gate": gate,
            "closed": closed,
        }

    def verify(self, path):
        """Compare the actual 2D recording to fresh serial and compiled-lookup runs."""
        reference = Run(self.stream)
        check = parity(
            reference, Run(self.stream, native_leader.build().lookup), self.directory
        )
        if not check["passed"]:
            return check
        with Path(path).open("rb") as file:
            result = check_records(reference, file, self.directory)
        return {**check, **result}

    def inject(self):
        """Change a single held lane in a private copy, retaining the first mismatch."""
        tick = self.holds["pass"]
        rows = self.view.records.copy()
        record = json.loads(rows[tick])
        candidate = record["state"]["sample"]["frame"]["candidate"]
        vehicles = candidate["vehicles"]
        index = next(i for i, v in enumerate(vehicles) if v["slot"] == 0)
        held = vehicles[index]["lanes"]
        if held != [2, 1]:
            raise ValueError("Expected a two-lane claim")
        held[0] = 3
        rows[tick] = json_bytes(record) + b"\n"
        check = check_records(self.reference, rows, self.directory)
        first = check["first"] or {}
        check["detected"] = (
            not check["passed"]
            and check["matched"] == check["total"] - 1
            and first.get("tick") == tick
            and first.get("field")
            == f"state.sample.frame.candidate.vehicles[{index}].lanes[0]"
        )
        return check

    def report(self):
        return {
            **self.result,
            "seed": self.seed,
            "holds": self.holds,
            "timed_pairs": self.repeats,
            "median_us": self.costs,
            "largest_stage": {
                name: max(STAGES, key=lambda key, c=cost: c[key])
                for name, cost in self.costs.items()
            },
            "cases": {
                case: {
                    "records": manifest["duration"] + 1,
                    "vehicles": len(manifest["demand"]),
                }
                for case, manifest in self.view.setup["variants"].items()
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--early", action="store_true")
    parser.add_argument(
        "--commands", type=Path, help="Read the bounded v001 command file"
    )
    parser.add_argument("--write-commands", type=Path)
    parser.add_argument("--turns", type=Path, help="Write the Python reference turns")
    parser.add_argument("--check", type=Path)
    parser.add_argument("--inject", action="store_true")
    parser.add_argument("--pairs", type=int, default=2)
    args = parser.parse_args()
    if args.commands:
        if args.seed is not None or args.early:
            parser.error("The command file includes seed and report time")
        with args.commands.open("rb") as file:
            stream = file.read(LIMIT + 1)
    else:
        stream = commands(
            42 if args.seed is None else args.seed, warning=28 if args.early else 32
        )
    study = Study(stream=stream, repeats=args.pairs)
    report = study.report()
    passed = report["passed"]
    if args.write_commands:
        with args.write_commands.open("xb") as file:
            file.write(json_bytes(decode(stream)) + b"\n")
    if args.turns:
        with args.turns.open("xb") as file:
            file.writelines(study.reference.turns())
    if args.check:
        report["recording"] = study.verify(args.check)
        passed &= report["recording"]["passed"]
    if args.inject:
        report["fault_copy"] = study.inject()
        passed &= report["fault_copy"]["detected"]
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
