"""Compare complete, independently audited lane policies on identical demand."""

import argparse
import csv
import hashlib
import json
from array import array
from dataclasses import dataclass
from pathlib import Path

from day_demand import DemandSample
from native_day_study import (
    DIRECTION_TOTALS,
    MIDNIGHT,
    STEPS,
    read_report,
    total,
)
from native_demand_reference import _encode
from native_peak_study import integer, require, timing
from native_trip_study import DAY_SHA256
from sim_identity import json_bytes

MODES = ("mandatory", "mixed", "all", "toggle")
PAIRS = {
    "One driver": ("mixed", "toggle"),
    "Mixed": ("mandatory", "mixed"),
    "All eligible": ("mandatory", "all"),
}
TOTAL = sum(DIRECTION_TOTALS)
WEST = DIRECTION_TOTALS[0]


def _read(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f"Oversized {path.name}")
    return data


def _check_hash(path, receipt):
    require(path.stat().st_size == receipt["bytes"], f"Changed {path.name} size")
    with path.open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == receipt["sha256"],
            f"Changed {path.name} bytes",
        )


def _stable(report):
    # Performance and recorder high-water marks never enter simulation equality.
    return {
        k: v
        for k, v in report.items()
        if k not in ("arch", "os", "run_ns", "loop_ns", "metrics", "receipt")
    }


def _snapshot(root, mode):
    d = root / mode
    r = read_report(d)
    require(r["passed"] and not r["cutoff"], f"{mode} reached cutoff")
    _check_hash(d / "day.jsonl", r["receipt"])
    with (d / "day.jsonl").open("rb") as stream:
        setup = json.loads(stream.readline(262145))["setup"]
    return r, setup


class Case:
    """Retain parallel integer columns. Only the two selected paths need a close-up."""

    def __init__(self, root, mode, slot, proof):
        self.mode = mode
        self.report, setup = _snapshot(root, mode)
        r = self.report
        self.net = setup["networks"][0]
        self.steps = r["steps"]
        duration = (self.steps + STEPS - 1) // STEPS
        self.metrics = {
            k: timing(r["metrics"][k], parallel=k == "two", start=0, end=duration)
            for k in ("one", "two")
        }
        receipt = r["policy"]
        require(
            receipt["mode"] == mode and receipt["west_slot"] == slot,
            "Wrong arm or driver",
        )
        if mode == "mandatory":
            require(
                r["receipt"]["sha256"] == DAY_SHA256 and "lane_policy" not in setup,
                "Mandatory run differs from the accepted #0080 day",
            )
        else:
            require(
                setup["lane_policy"]
                == {"mode": mode, "toggle_slot": slot if mode == "toggle" else None},
                "Wrong recorded permission",
            )
        raw = _read(root / mode / "policy.json", 128 * 1024 * 1024)
        require(
            len(raw) == receipt["bytes"]
            and hashlib.sha256(raw).hexdigest() == receipt["sha256"],
            "Changed policy evidence",
        )
        data = json.loads(raw)
        del raw
        require(
            data["schema"] == "citiesspire.policy-day.v1"
            and data["mode"] == mode
            and data["west_slot"] == slot,
            "Wrong policy data",
        )
        trips = data["trips"]
        require(tuple(map(len, trips)) == DIRECTION_TOTALS, "Missing trips")
        self.focus = trips[0][slot]
        self.request = array("I")
        self.exit = array("I")
        self.brakes = array("I")
        self.braking = array("I")
        self.wait = array("I")
        self.passes = array("I")
        self.routes = bytearray()
        self.trucks = bytearray()
        for direction, rows in enumerate(trips):
            for i, row in enumerate(rows):
                (
                    request,
                    admit,
                    exit_tick,
                    starts,
                    braking,
                    waiting,
                    changes,
                    truck,
                    route,
                    enabled,
                ) = row
                expected = (
                    mode == "all"
                    or mode != "mandatory"
                    and (
                        i % 2 == 0 or mode == "toggle" and direction == 0 and i == slot
                    )
                )
                require(
                    enabled is expected and (not changes or (enabled and not truck)),
                    "Permission mismatch",
                )
                require(
                    0 <= request <= admit < exit_tick < self.steps
                    and 0 <= starts <= braking <= exit_tick - admit
                    and admit - request <= waiting <= exit_tick - request,
                    "Incomplete trip accounting",
                )
                self.request.append(request)
                self.exit.append(exit_tick)
                self.brakes.append(starts)
                self.braking.append(braking)
                self.wait.append(waiting)
                self.passes.append(changes)
                self.routes.append(route)
                self.trucks.append(truck)
        self.waiting = sum(self.wait)
        self.starts = sum(self.brakes)
        self.braking_steps = sum(self.braking)
        self.pass_count = sum(self.passes)
        self.backlog = total(r["midnight"], "unfinished")
        self.clearance = r["clearance_steps"]
        self.travel = sum(self.exit) - sum(self.request) + TOTAL
        self.peak = r["peak_waiting"]
        require(
            self.waiting == sum(receipt["waiting_steps"])
            and self.travel == sum(r["arrived_travel_steps"])
            and self.backlog == sum(t >= MIDNIGHT for t in self.exit)
            and sum(self.trucks) == 5960,
            "Wrong daily totals",
        )
        self.samples = data["samples"]
        self.events = [e for e in data["events"][0] if e[1] == slot]
        self.poses = {
            tick: (link, front, speed)
            for tick, link, front, speed in data["trajectory"]
        }
        self.truck = {
            tick: (who, link, front, speed)
            for tick, who, link, front, speed in data["truck"]
        }
        self._inspect(slot)
        self.signature = {
            "day": r["receipt"]["sha256"],
            "policy": receipt["sha256"],
            "steps": self.steps,
            "midnight": self.backlog,
            "peak_waiting": self.peak,
            "clearance_steps": self.clearance,
            "waiting_steps": self.waiting,
            "brake_starts": self.starts,
            "passes": self.pass_count,
        }
        require(
            json_bytes(proof) == json_bytes(self.signature),
            "Report differs from headless audit",
        )

    def _inspect(self, slot):
        admit, end = self.focus[1:3]
        require(
            len(self.poses) == end - admit
            and all(k == admit + i for i, k in enumerate(self.poses)),
            "Selected history has gaps",
        )
        require(len(self.events) == 4 * self.passes[slot], "Unfinished maneuver")
        expected = 0
        for i in range(0, len(self.events), 4):
            out, clear, back, home = self.events[i : i + 4]
            require(
                admit <= out[0] < clear[0] < back[0] < home[0] < end
                and [e[4] for e in (out, clear, back, home)]
                == [True, False, True, False]
                and out[2:4]
                == clear[2:4]
                == list(reversed(back[2:4]))
                == list(reversed(home[2:4])),
                "Broken lane history",
            )
            links = self.net["links"]
            start, target = out[2:4]
            a, b = [links[n]["key"].split(".") for n in (start, target)]
            require(
                a[1] == b[1] == "deck"
                and a[-1] == b[-1]
                and abs(int(a[2][1:]) - int(b[2][1:])) == 1,
                "Pass on unconnected lanes",
            )
            who = None
            for tick in range(out[0], home[0] + 1):
                other, link, front, speed = self.truck[tick]
                current, pos, _ = self.poses[tick]
                require(
                    current == (target if clear[0] <= tick < home[0] else start)
                    and link == start
                    and integer(other, 0, WEST - 1)
                    and self.trucks[other]
                    and (who is None or who == other)
                    and 0 <= speed <= 1250
                    and 0 <= front < links[link]["length_mm"],
                    "Inconsistent truck history",
                )
                if tick != out[0]:
                    require(front - self.truck[tick - 1][2] == speed, "Truck jumped")
                if tick < clear[0]:
                    require(front - pos >= 14000, "Truck rear gap lost before release")
                elif tick >= back[0]:
                    require(pos - front >= 6500, "Car rear gap lost during return")
                who = other
                expected += 1
        require(expected == len(self.truck), "Truck movement outside pass")


@dataclass(frozen=True)
class Effects:
    earlier: int
    later: int
    same: int
    gained: int
    lost: int
    best: int | None
    worst: int | None
    selected: int

    @property
    def net(self):
        return self.gained - self.lost


def compare(base, variant, slot):
    """Positive values are movements saved. Keep unchanged and harmful outcomes."""
    earlier = later = same = gained = lost = 0
    best = worst = None
    high = low = 0
    for i, (a, b) in enumerate(zip(base.exit, variant.exit, strict=True)):
        delta = a - b
        if delta > 0:
            earlier += 1
            gained += delta
            if delta > high:
                best, high = i, delta
        elif delta < 0:
            later += 1
            lost -= delta
            if delta < low:
                worst, low = i, delta
        else:
            same += 1
    require(gained - lost == base.travel - variant.travel, "Unbalanced trip deltas")
    return Effects(
        earlier,
        later,
        same,
        gained,
        lost,
        best,
        worst,
        base.exit[slot] - variant.exit[slot],
    )


def identity(index):
    return ("west", index) if index < WEST else ("east", index - WEST)


def origin(case, index):
    side, slot = identity(index)
    request = DemandSample(slot, case.request[index] // STEPS, bool(case.trucks[index]))
    return json.loads(_encode(42, side, request))


class Study:
    seed = 42

    def __init__(self, root):
        self.root = Path(root)
        try:
            self._load()
        except (
            KeyError,
            IndexError,
            TypeError,
            OverflowError,
            RecursionError,
            AttributeError,
        ) as exc:
            raise ValueError("Incomplete or malformed lane comparison") from exc

    def _load(self):
        raw = _read(self.root / "audit.json", 32768)
        audit = json.loads(raw)
        self.audit = raw
        self.slot = slot = audit["west_slot"]
        require(
            audit["schema"] == "citiesspire.lane-audit.v1"
            and integer(slot, 1, WEST - 1)
            and slot % 2 == 1,
            "Expected an odd westbound slot",
        )
        self.cases = {}
        for mode in MODES:
            try:
                c = Case(self.root, mode, slot, audit["cases"][mode])
                self.cases[mode] = c
            except (OSError, ValueError) as exc:
                raise ValueError(f"{mode} comparison incomplete. {exc}") from exc
            first = self.cases["mandatory"]
            require(
                first.request == c.request
                and first.trucks == c.trucks
                and first.routes == c.routes
                and first.net == c.net,
                "Changed inputs",
            )
        base, variant = self.cases["mixed"], self.cases["toggle"]
        require(
            base.exit[WEST:] == variant.exit[WEST:]
            and base.brakes[WEST:] == variant.brakes[WEST:],
            "West-only change affected independent eastbound traffic",
        )
        self._check_driver(base, variant)
        self.net = base.net
        self.person = origin(base, slot)
        self.effects = {
            name: compare(self.cases[a], self.cases[b], slot)
            for name, (a, b) in PAIRS.items()
        }
        self.matched = sum(case.steps for case in self.cases.values())
        self.holds = self._holds(base, variant)
        self.end = max(self.holds.values())

    @staticmethod
    def _check_driver(base, variant):
        # Admission and all pre-decision positions must agree. Without
        # an accepted maneuver the complete traffic outcome must agree.
        require(base.focus[:2] == variant.focus[:2], "Changed selected admission")
        start = variant.events[0][0] if variant.events else variant.focus[2]
        for tick in range(base.focus[1], start):
            require(
                base.poses.get(tick) == variant.poses[tick],
                f"Driver changes before permission is used at {tick}",
            )
        if not variant.events:
            require(
                base.exit == variant.exit
                and base.brakes == variant.brakes
                and base.wait == variant.wait
                and base.passes == variant.passes
                and base.braking == variant.braking,
                "Changed outcome without a pass",
            )

    def _holds(self, a, b):
        end = max(c.steps for c in self.cases.values()) - 1
        arrivals = max(a.exit[self.slot], b.exit[self.slot])
        holds = {"Request": a.focus[0]}
        if b.events:
            out, clear, back, home = b.events[:4]
            holds.update(
                {"Before": out[0] - 1, "Pull out": out[0], "Lane clear": clear[0]}
            )
            alongside = next(
                (t for t in range(clear[0], back[0]) if b.poses[t][1] >= b.truck[t][2]),
                None,
            )
            if alongside is not None:
                holds["Alongside"] = alongside
            holds.update({"Return": back[0], "Back in": home[0]})
        first = min(a.exit[self.slot], b.exit[self.slot])
        if first != arrivals:
            holds["First exit"] = first
        # The last trip can itself clear the workday. Give that tick
        # one control and one meaning, even for a custom late selection.
        if arrivals < end and arrivals != MIDNIGHT - 1:
            holds["Arrivals"] = arrivals
        if holds["Request"] < MIDNIGHT - 1 < end and MIDNIGHT - 1 not in holds.values():
            holds["Midnight"] = MIDNIGHT - 1
        holds["Clear"] = end
        return dict(sorted(holds.items(), key=lambda item: item[1]))

    def verify(self):
        require(_read(self.root / "audit.json", 32768) == self.audit, "Audit changed")
        for mode, case in self.cases.items():
            report, _ = _snapshot(self.root, mode)
            require(
                json_bytes(_stable(report)) == json_bytes(_stable(case.report))
                and report["receipt"]["sha256"] == case.signature["day"],
                f"Changed {mode} summary",
            )
            _check_hash(self.root / mode / "policy.json", report["policy"])
        return self.matched

    def export(self, path):
        with Path(path).open("x", newline="", encoding="utf8") as f:
            out = csv.writer(f, lineterminator="\n")
            out.writerow(
                [
                    "comparison",
                    "direction",
                    "slot",
                    "citizen_id",
                    "vehicle_id",
                    "request_tick",
                    "base_exit_tick",
                    "case_exit_tick",
                    "steps_saved",
                    "brake_starts_base",
                    "brake_starts_case",
                    "waiting_steps_base",
                    "waiting_steps_case",
                    "passes_base",
                    "passes_case",
                ]
            )
            for index in range(TOTAL):
                row = origin(self.cases["mandatory"], index)
                for name, (left, right) in PAIRS.items():
                    a, b = self.cases[left], self.cases[right]
                    out.writerow(
                        [
                            name,
                            *identity(index),
                            row["driver"]["id"],
                            row["vehicle"]["id"],
                            a.request[index],
                            a.exit[index],
                            b.exit[index],
                            a.exit[index] - b.exit[index],
                            a.brakes[index],
                            b.brakes[index],
                            a.wait[index],
                            b.wait[index],
                            a.passes[index],
                            b.passes[index],
                        ]
                    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--csv", type=Path, help="New file with all matched trip pairs")
    args = p.parse_args()
    try:
        s = Study(args.root)
        for name, (left, right) in PAIRS.items():
            e = s.effects[name]
            a, b = s.cases[left], s.cases[right]
            print(
                f"{name} ({left} to {right})   Earlier {e.earlier:,}   Later {e.later:,}   Same {e.same:,}"
            )
            print(
                f"  Selected west {s.slot} saved {e.selected / 12:+.2f} s. Other trips saved {(e.net - e.selected) / 12:+.2f} s combined."
            )
            print(
                f"  Brake starts {a.starts:,} to {b.starts:,}. Peak waiting {a.peak:,} to {b.peak:,}."
            )
            print(
                f"  Midnight unfinished {a.backlog:,} to {b.backlog:,}. Clearance {a.clearance / 12:.2f} to {b.clearance / 12:.2f} s."
            )
        if args.csv:
            s.export(args.csv)
    except (ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
