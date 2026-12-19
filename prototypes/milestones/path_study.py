"""A matched, headless experiment for path restrictions across two signals."""

import argparse
import json
from dataclasses import asdict
from itertools import zip_longest

from path_flow import Trial, demand
from path_rules import NORTH, SOUTH, Network
from run_trace import SCHEMA, default_directory
from scaling_study import save_mismatch
from sim_identity import creation, json_bytes
from trace_ids import new_run_id, new_session_id
from turn_export import TurnStream


def measures(rows):
    """Travel already includes waiting. Report missing trips separately."""
    completed = [o["travel"] for o in rows if o["status"] == "completed"]
    return {
        "requested": len(rows),
        "completed": len(completed),
        "unserved": sum(o["status"] == "unserved" for o in rows),
        "unfinished": sum(o["status"] == "unfinished" for o in rows),
        "mean": sum(completed) / len(completed) if completed else None,
        "waiting": sum(o["wait"] for o in rows),
        "detours": sum(o["detour"] for o in rows),
    }


def route_measures(arm: Trial):
    # Group by requested movement and actual path, including requests with no path.
    groups = {}
    for o in arm.outcomes.values():
        key = o["entry"], o["exit"], tuple(o["path"])
        groups.setdefault(key, []).append(o)
    return [
        {"entry": a, "exit": b, "path": list(path), **measures(rows)}
        for (a, b, path), rows in sorted(groups.items())
    ]


class Study:
    """Apply one ordered ban. Both trials see the same network and requests."""

    def __init__(self, seed=42, side="south", bypass=True):
        if side not in ("south", "north"):
            raise ValueError("Choose south or north")
        self.seed, self.side, self.bypass = seed, side, bypass
        self.network = Network()
        self.direct, self.opposite = (
            (SOUTH, NORTH) if side == "south" else (NORTH, SOUTH)
        )
        self.probe = 0 if side == "south" else 1
        self.loop = "west_loop" if side == "south" else "east_loop"
        if not bypass:
            del self.network.links[self.loop]
            del self.network.moves[self.loop]
            for key, moves in self.network.moves.items():
                self.network.moves[key] = tuple(m for m in moves if m != self.loop)

        self.bans = (self.direct,)
        a, median, b = self.direct
        self.paths = self.network.paths(a, b)
        self.alternate = self.network.route(a, b, self.bans) or ()
        if self.direct not in self.paths or (
            self.alternate and self.alternate not in self.paths
        ):
            raise ValueError("Preview and routing disagree")
        self.movements = {
            "return": (a, b),
            "first": (a, "w_out" if side == "south" else "e_out"),
            "second": ("e_in" if side == "south" else "w_in", b),
            "opposite": (self.opposite[0], self.opposite[-1]),
            "through": ("e_in", "w_out") if side == "south" else ("w_in", "e_out"),
        }
        self.preview = {
            key: self.network.route(*pair, self.bans)
            for key, pair in self.movements.items()
        }
        self.history_free = self.network.route(median, b, self.bans)
        self.with_entry = self.network.route(median, b, self.bans, history=(a,))
        trips = demand(seed)
        self.probes = {
            key: next(t["slot"] for t in trips if (t["entry"], t["exit"]) == pair)
            for key, pair in self.movements.items()
        }
        self.base = Trial(seed, network=self.network, requests=trips)
        self.candidate = Trial(seed, self.bans, network=self.network, requests=trips)
        self.end = max(self.base.end, self.candidate.end)
        self.groups = {
            key: (self.group(self.base, pair), self.group(self.candidate, pair))
            for key, pair in self.movements.items()
        }
        self.groups["all"] = self.group(self.base), self.group(self.candidate)
        self.replan = self.base.outcomes[self.probe]["replan_tick"]
        self.peak = max(
            range(self.end + 1), key=lambda t: self.candidate.at(t)["counts"]["queued"]
        )
        self.holds = tuple(
            sorted({t for t in (self.replan, self.peak) if t and t < self.end})
        )

    @staticmethod
    def group(arm, movement=None):
        return measures(
            [
                o
                for o in arm.outcomes.values()
                if movement is None or (o["entry"], o["exit"]) == movement
            ]
        )

    def setup(self, applied: bool):
        arm = self.candidate if applied else self.base
        return {
            "scenario": "path_restrictions",
            "duration": arm.end,
            "demand": [
                dict(r, created_tick=r["arrival"], created_substep=0)
                for r in arm.requests
            ],
            "layout": {
                "version": "citiesspire.divided.v1",
                "links": [
                    {
                        **asdict(link),
                        "id": link.id,
                        "created_tick": 0,
                        "created_substep": 0,
                    }
                    for _, link in sorted(self.network.links.items())
                ],
                "nodes": [
                    dict(
                        creation(
                            0, "junction", name, world="path-junctions", created_tick=0
                        ),
                        key=name,
                    )
                    for name in ("A", "B")
                ],
                "turns": self.network.moves,
                "bans": self.bans if applied else (),
            },
        }

    def sample(self, applied: bool, tick: int):
        arm = self.candidate if applied else self.base
        frame = arm.frames[tick]
        if tick != arm.end:
            return frame
        return dict(
            frame,
            outcomes=[arm.outcomes[k] for k in sorted(arm.outcomes)],
            paths=route_measures(arm),
        )

    def turns(self, applied: bool):
        stream = TurnStream()
        identity = {
            "schema": SCHEMA,
            "seed": self.seed,
            "session_id": new_session_id(),
            "run_id": new_run_id(),
            "demo": True,
        }
        setup = self.setup(applied)
        stream.consume({**identity, "event": "run_start", "tick": 0, **setup})
        for tick in range(setup["duration"] + 1):
            record = stream.consume(
                {
                    **identity,
                    "event": "path_frame",
                    "tick": tick,
                    "sample": self.sample(applied, tick),
                }
            )
            yield json_bytes(record) + b"\n"

    def report(self):
        def result(arm):
            return {
                "end": arm.end,
                "counts": arm.frames[-1]["counts"],
                "probe": arm.outcomes[self.probe],
                "paths": route_measures(arm),
            }

        return {
            "seed": self.seed,
            "side": self.side,
            "bypass": self.bypass,
            "ban": self.direct,
            "preview": self.preview,
            "movements": self.groups,
            "base": result(self.base),
            "candidate": result(self.candidate),
        }


def check(study: Study, *, evidence=None):
    """Rebuild both trials and compare every canonical turn including outcomes."""
    other = Study(study.seed, study.side, study.bypass)
    total = 0
    for applied in (False, True):
        for tick, (left, right) in enumerate(
            zip_longest(study.turns(applied), other.turns(applied), fillvalue=b"")
        ):
            if left != right:
                folder = (
                    evidence
                    if evidence is not None
                    else default_directory().parent / "path-differences"
                )
                save_mismatch(left, right, tick, root=folder)
                raise ValueError(f"{'ban' if applied else 'open'} tick {tick}")
            total += 1
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--side", choices=("south", "north"), default="south")
    parser.add_argument("--no-bypass", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    study = Study(args.seed, args.side, not args.no_bypass)
    result = study.report()
    if args.check:
        result["matched"] = check(study)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
