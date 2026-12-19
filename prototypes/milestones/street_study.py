"""Matched traffic and frontage impacts for one editable, 100 m street block."""

import argparse
import json
from collections import Counter
from dataclasses import asdict
from itertools import zip_longest
from pathlib import Path

import street_catalog as catalog
import street_flow
from path_study import measures, route_measures
from run_trace import SCHEMA, default_directory
from scaling_study import save_mismatch
from sim_identity import creation, json_bytes
from trace_ids import new_run_id, new_session_id
from turn_export import TurnStream

BYPASSES = {"ab_bypass", "ba_bypass"}


def group(base, arm, slots):
    """Never count an unfinished or lost trip as time saved."""
    a = [base.outcomes[i] for i in slots]
    b = [arm.outcomes[i] for i in slots]
    changes = [
        left["travel"] - right["travel"]
        for left, right in zip(a, b, strict=True)
        if left["status"] == right["status"] == "completed"
    ]
    return {
        "base": measures(a),
        "plan": measures(b),
        "paired": len(changes),
        "faster": sum(t > 0 for t in changes),
        "slower": sum(t < 0 for t in changes),
        "same": changes.count(0),
        "net_saved": sum(changes),
    }


class Study:
    """Both arms start from the original city with precisely the same requests."""

    def __init__(
        self,
        seed=42,
        key="base",
        bypass=True,
        custom: Path | None = None,
        *,
        definition: dict | None = None,
    ):
        self.seed, self.key, self.bypass, self.custom = seed, key, bypass, custom
        if definition is not None and (key != "custom" or custom is not None):
            raise ValueError("A saved custom definition replaces the input file")
        self.street = (
            catalog.from_snapshot(definition)
            if definition is not None
            else catalog.load(key, custom=custom)
        )
        self.impact = catalog.impact(self.street)
        self.removed = len(self.impact.removed)
        self.affected = len(self.impact.affected)
        self.access = {
            t["slot"]: street_flow.plan(self.street, t, bypass=bypass)
            for t in street_flow.demand(seed)
        }
        self.base = street_flow.Trial(seed, catalog.load("base"), bypass=bypass)
        self.arm = street_flow.Trial(seed, self.street, bypass=bypass)
        if self.base.requests != self.arm.requests:
            raise ValueError("Street plans must have identical demand")
        self.by_slot = {t["slot"]: t for t in self.arm.requests}
        self.end = max(self.base.end, self.arm.end)
        for slot, preview in self.access.items():
            out = self.arm.outcomes[slot]
            if (not preview) != (out["status"] == "unserved"):
                raise ValueError(f"Access mismatch for slot {slot}")
            if (
                preview
                and out["status"] == "completed"
                and tuple(out["path"]) != tuple(preview)
            ):
                raise ValueError(f"Route mismatch for slot {slot}")
        self.slots = {
            name: [
                slot
                for slot, t in self.by_slot.items()
                if name == "all" or t["kind"] == name
            ]
            for name in ("car", "truck", "all")
        }
        self.groups = {
            name: group(self.base, self.arm, slots)
            for name, slots in self.slots.items()
        }
        self.crossing = [
            slot
            for slot in self.slots["truck"]
            if {"ab", "ba"}.intersection(self.base.outcomes[slot]["path"])
        ]
        self.local = [slot for slot in self.crossing if self.by_slot[slot]["local"]]
        self.probe = next((slot for slot in self.crossing if slot not in self.local), 0)
        self.peak = max(
            range(self.arm.end + 1), key=lambda t: self.arm.at(t)["counts"]["queued"]
        )
        self.entry = next(
            (
                f["tick"]
                for f in self.arm.frames
                if any(
                    v["link"] in self.display_links and not v["crossing"]
                    for v in f["vehicles"]
                )
            ),
            None,
        )
        self.holds = tuple(
            sorted({t for t in (self.entry, self.peak) if t and t < self.end})
        )

    @property
    def display_links(self):
        return {lane.key for lane in self.street.lanes} | BYPASSES

    def setup(self):
        # Capture the actual definition, not an external path or a preview click.
        return {
            "scenario": "street_types",
            "case": self.key,
            "duration": self.arm.end,
            "demand": [
                dict(t, created_tick=t["arrival"], created_substep=0)
                for t in self.arm.requests
            ],
            "layout": {
                "version": "citiesspire.block.v1",
                "definition": self.street.snapshot(),
                "bypass": self.bypass,
                "parts": [
                    {"key": part.key, "id": part.id} for part in self.street.parts
                ],
                "links": [
                    dict(asdict(link), id=link.id)
                    for _, link in sorted(self.arm.network.links.items())
                ],
                "turns": self.arm.network.moves,
                "nodes": [
                    dict(
                        creation(
                            0, "junction", n, world="path-junctions", created_tick=0
                        ),
                        key=n,
                    )
                    for n in ("A", "B")
                ],
                "row_m": catalog.ROW,
                "parcels": [asdict(parcel) for parcel in catalog.PARCELS],
                "removed": [parcel.building_id for parcel in self.impact.removed],
                "affected": [parcel.id for parcel in self.impact.affected],
            },
        }

    def sample(self, tick: int):
        frame = self.arm.at(tick)
        if frame["tick"] != self.arm.end:
            return frame
        return dict(
            frame,
            outcomes=[self.arm.outcomes[i] for i in sorted(self.arm.outcomes)],
            paths=route_measures(self.arm),
            comparison=self.groups,
        )

    def turns(self):
        stream = TurnStream()
        common = {
            "schema": SCHEMA,
            "seed": self.seed,
            "demo": True,
            "run_id": new_run_id(),
            "session_id": new_session_id(),
        }
        stream.consume({**common, "event": "run_start", "tick": 0, **self.setup()})
        for tick in range(self.arm.end + 1):
            row = stream.consume(
                {
                    **common,
                    "event": "street_frame",
                    "tick": tick,
                    "sample": self.sample(tick),
                }
            )
            yield json_bytes(row) + b"\n"

    def report(self):
        return {
            "key": self.key,
            "seed": self.seed,
            "bypass": self.bypass,
            "street": self.street.snapshot(),
            "width_m": self.street.width,
            "land_m2": self.impact.extra_area,
            "affected": self.affected,
            "removed": self.removed,
            "buildings": [asdict(p) for p in self.impact.removed],
            "uses": dict(Counter(p.use for p in self.impact.removed)),
            "original": self.base.frames[-1]["counts"],
            "plan": self.arm.frames[-1]["counts"],
            "end": self.arm.end,
            "base_end": self.base.end,
            "peak": self.peak,
            "first_entry": self.entry,
            "groups": self.groups,
            "paths": route_measures(self.arm),
            "requests": [
                {
                    "slot": i,
                    "kind": t["kind"],
                    "local": t["local"],
                    "preview": self.access[i],
                    "base": self.base.outcomes[i],
                    "plan": self.arm.outcomes[i],
                }
                for i, t in self.by_slot.items()
            ],
        }


class Editor:
    """An unapplied proposal cannot change the running layout or its clock."""

    def __init__(self, seed=42, custom: Path | None = None):
        self.active = Study(seed)
        self.custom = custom
        self.pending: Study | None = None

    @property
    def shown(self):
        return self.pending or self.active

    def preview(self, key, bypass):
        proposal = Study(
            self.active.seed, key, bypass, self.custom if key == "custom" else None
        )
        self.pending = proposal

    def cancel(self):
        self.pending = None

    def apply(self):
        if self.pending is None:
            raise ValueError("Preview a street before applying")
        self.active = self.pending
        self.pending = None
        return self.active


def verify(study: Study, *, evidence=None):
    """Rerun the chosen configuration independently and retain a first difference."""
    definition = study.street.snapshot() if study.key == "custom" else None
    other = Study(study.seed, study.key, study.bypass, definition=definition)
    for tick, (left, right) in enumerate(
        zip_longest(study.turns(), other.turns(), fillvalue=b"")
    ):
        if left != right:
            folder = (
                evidence
                if evidence is not None
                else default_directory().parent / "street-differences"
            )
            save_mismatch(left, right, tick, root=folder)
            raise ValueError(f"Mismatch at tick {tick}")
    return study.arm.end + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--plan", choices=(*catalog.KEYS, "all"), default="all")
    parser.add_argument("--custom", type=Path)
    parser.add_argument("--no-bypass", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = {}
    for key in catalog.KEYS if args.plan == "all" else (args.plan,):
        study = Study(
            args.seed, key, not args.no_bypass, args.custom if key == "custom" else None
        )
        result[key] = study.report()
        if args.check:
            result[key]["matched"] = verify(study)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
