"""Replay the moving diversion case with independent leader lookups."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

import native_leader
from choice_flow import ACCEL, BRAKE, CHANGE, GAP, STEPS, PythonLookup
from diversion_flow import FOCUS, MODES, OPEN_STEP, Routing, simulate
from loop_study import compare
from native_queue_study import compare as compare_bytes
from native_study import RecordingLookup
from run_trace import default_directory
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id
from turn_export import TurnStream


def committed_frames(trial, routing):
    """Fold entered segments separately from planned segments, including failures."""
    history = {r["slot"]: [] for r in trial.requests}
    resolved = {}
    route = "freeway"
    for frame in trial.frames:
        step = frame["step"]
        counts = frame["counts"]
        counts["brake_events"] = counts.pop("braking")
        for event in frame["events"]:
            slot = event["slot"]
            match event["event"]:
                case "enter":
                    history[slot].append(event["segment"])
                case "plan" if slot == FOCUS:
                    route = event["path"][2] if event["path"] else "none"
                case "complete" | "no_route":
                    resolved[slot] = step
                case _:
                    pass
        car = next((v for v in frame["vehicles"] if v["slot"] == FOCUS), None)
        status = "pending"
        if FOCUS in resolved:
            status = trial.outcomes[FOCUS]["status"]
        elif car:
            status = "waiting" if car["stopped"] else "moving"
        frame.update(
            substep=step % STEPS,
            city_tick=routing.origin_tick + step // STEPS,
            history=history[FOCUS].copy(),
            status=status,
            route=route,
            closed=len(routing.bans) if step >= routing.closure else 0,
            informed=bool(routing.bans) and step >= routing.report,
            gate_open=step >= OPEN_STEP,
        )
    ledger = []
    for slot, outcome in sorted(trial.outcomes.items()):
        item = {**outcome, "history": history[slot], "resolved_step": resolved[slot]}
        item["brake_events"] = item.pop("braking")
        ledger.append(item)
    trial.frames[-1]["outcomes"] = ledger


class Run:
    def __init__(self, lookup, seed=42, mode="original", *, late=True, dispatcher=None):
        self.seed = seed
        self.mode = mode
        self.routing = Routing(seed, mode, late=late)
        self.queries = []
        self.trial = simulate(
            self.routing, RecordingLookup(lookup, self.queries), dispatcher
        )
        self.end = self.trial.end
        committed_frames(self.trial, self.routing)

    def setup(self):
        r = self.routing
        return {
            "scenario": "integrated_diversion",
            "duration": self.end,
            "steps_per_tick": STEPS,
            "demand": deepcopy(r.requests),
            "layout": r.layout(self.seed),
            "inputs": {
                "model": "integrated-diversion-v001",
                "mode": self.mode,
                "first_tick": r.origin_tick,
                "target_slot": FOCUS,
                "close_step": r.closure if r.bans else None,
                "blocked_movements": [list(ban) for ban in r.bans],
                "warn_after_tick": r.report_tick if r.bans else None,
                "open_step": OPEN_STEP,
                "order": "least cost then lexical path, front first then slot",
                "gap": GAP,
                "change": CHANGE,
                "rear_exit": True,
                "acceleration": ACCEL,
                "brake_limit": BRAKE,
            },
        }

    def sample(self, step):
        if type(step) is not int or not 0 <= step <= self.end:
            raise ValueError("Step outside diversion recording")
        return deepcopy(self.trial.frames[step])

    def turns(self):
        stream = TurnStream()
        host = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
        }
        stream.consume(dict(host, event="run_start", tick=0, **self.setup()))
        for step in range(self.end + 1):
            row = stream.consume(
                dict(host, event="diversion_frame", tick=step, sample=self.sample(step))
            )
            if row is None:
                raise ValueError("Missing diversion projection")
            yield json_bytes(row) + b"\n"


def stops(run):
    frames = run.trial.frames
    holds = {"approach": next(f["step"] for f in frames if "junction" in f["history"])}
    if run.routing.bans:
        if run.routing.closure < run.routing.decision:
            holds["closure"] = run.routing.closure
        holds["fork"] = run.routing.decision
        if run.mode == "detour":
            holds["surface"] = next(
                f["step"] for f in frames if "surface" in f["history"]
            )
    else:
        holds["fork"] = next(f["step"] for f in frames if "freeway" in f["history"])
    holds["waiting"] = next(
        f["step"]
        for f in frames
        if f["counts"]["queued"] == f["counts"]["unfinished"]
        and f["step"] > holds["fork"]
    )
    holds["release"] = OPEN_STEP
    holds["final"] = run.end
    return holds


def parity(view, reference, directory):
    result = compare(reference, view, directory)
    first = result["first_difference"]
    result["first"] = {**first, "tick": first["step"]} if first else None
    return result


class Study(Run):
    def __init__(self, seed=42, *, mode="original", directory=None, late=True):
        self.late = late
        self.directory = (
            directory
            if directory is not None
            else default_directory().parent / "diversion-differences"
        )
        super().__init__(native_leader.build().lookup(), seed, mode, late=late)
        self.result = parity(self, self.reference(), self.directory)
        self.holds = stops(self)

    def reference(self):
        return Run(PythonLookup(), self.seed, self.mode, late=self.late)

    def payload(self, step):
        frame = self.sample(step)
        return {
            "mode": self.mode,
            "phase": next(
                (k for k, v in self.holds.items() if v == step),
                "start" if step == 0 else "motion",
            ),
            "route": frame["route"],
            "closed": frame["closed"],
            **{
                k: frame["counts"][k]
                for k in ("completed", "queued", "unfinished", "unserved")
            },
            **{k: self.result[k] for k in ("matched", "total", "passed")},
        }

    def verify(self, path):
        reference = self.reference()
        view = Run(native_leader.build().lookup(), self.seed, self.mode, late=self.late)
        result = parity(view, reference, self.directory)
        if not result["passed"]:
            return result
        with Path(path).open("rb") as file:
            return compare_bytes(reference.turns(), file, directory=self.directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--mode", choices=MODES, default="detour")
    parser.add_argument(
        "--early",
        action="store_true",
        help="Use the earlier fixture warning after tick 28",
    )
    parser.add_argument("--turns", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument(
        "--inject",
        action="store_true",
        help="Corrupt only a private copy of the selected route",
    )
    args = parser.parse_args()
    study = Study(args.seed, mode=args.mode, late=not args.early)
    report = {
        **study.result,
        "mode": study.mode,
        "holds": study.holds,
        "outcomes": study.sample(study.end)["outcomes"],
    }
    passed = study.result["passed"]
    if args.turns:
        with args.turns.open("xb") as file:
            file.writelines(study.reference().turns())
    if args.check:
        report["recording"] = study.verify(args.check)
        passed &= report["recording"]["passed"]
    if args.inject:
        records = list(study.turns())
        step = study.holds["fork"]
        copy = json.loads(records[step])
        copy["state"]["sample"]["route"] = "invalid"
        records[step] = json_bytes(copy) + b"\n"
        fault = compare_bytes(study.turns(), records, directory=study.directory)
        report["fault_copy"] = fault["first"]
        passed &= not fault["passed"] and fault["first"]["tick"] == step
    print(json.dumps(report, indent=2, allow_nan=False))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
