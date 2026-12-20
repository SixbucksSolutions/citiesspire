"""Extract committed simulation samples from one diagnostic JSONL run.

Usage: python -B turn_export.py TRACE > turns.jsonl
Unknown diagnostic events are ignored; UI and timing metadata are never roots.
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import cast

from record_fields import unique_object
from sim_identity import creation, entity_id, json_bytes
from trace_ids import LEGACY_SCHEMA, recording_identity

SCHEMA = "citiesspire.turn.v2"
FIELDS = {
    "tick_snapshot": (
        "built",
        "route",
        "ramp",
        "roads",
        "arrivals",
        "exits",
        "vehicles",
        "awards",
        "new_awards",
        "counters",
        "road_stats",
        "incident",
        "lane_steps",
        "warning",
    ),
    "replay_tick": ("reference", "candidate"),
    "adoption_tick": ("reference", "candidate"),
    "policy_tick": ("reference", "candidate"),
    "binding_tick": ("reference", "candidate"),
    "feed_tick": ("reference", "candidate"),
    "road_frame": ("sample",),
    "junction_frame": ("early", "late"),
    "lane_frame": ("sample",),
    "driving_frame": ("left", "right"),
    "scaling_tick": ("reference",),
    "signal_frame": ("sample",),
    "crossing_frame": ("sample",),
    "demand_frame": ("sample",),
    "roadworks_frame": ("sample",),
    "path_frame": ("sample",),
    "street_frame": ("sample",),
    "day_frame": ("sample", "summary"),
    "diamond_frame": ("sample",),
    "choice_frame": ("sample",),
    "east_frame": ("sample",),
    "spillback_frame": ("sample",),
    "coverage_frame": ("sample",),
    "native_corridor_frame": ("sample",),
    "native_demand_frame": ("sample",),
    "stream_frame": ("sample",),
    "pass_frame": ("sample",),
    "diversion_frame": ("sample",),
    "client_frame": ("sample",),
    "sf_frame": ("sample",),
    "oakland_frame": ("sample",),
    "twoway_frame": ("sample",),
    "loop_frame": ("sample",),
    "weave_frame": ("sample",),
    "busy_frame": ("sample",),
}
SETUP = (
    "loads",
    "actuated",
    "percent",
    "program",
    "incidents_per_month",
    "inputs",
    "plan",
    "demand",
    "lengths",
    "layout",
    "hub",
    "block_until",
    "open_tick",
    "guidance_ticks",
    "release_tick",
    "steps",
    "steps_per_tick",
    "duration",
    "horizon",
    "variants",
    "surface_limit",
    "levels",
    "case",
)
OMIT = {
    "previous_substep_speed",
    "braking",
    "displayed",
    "tracked",
    "focus",
    "camera",
    "selected",
    "selection",
    "previous",
    "before",
    "previous_plan",
    "timestamp_utc",
    "elapsed_ns",
    "session_id",
    "run_id",
    "sequence",
    "full_run_ms",
    "first_difference",
    "one_ns",
    "many_ns",
    "timing",
    "paused",
    "running",
    "render_fraction",
}


def _clean[T](value: T) -> T:
    """Remove diagnostic keys while preserving each container/value type."""
    if isinstance(value, dict):
        return cast(
            T,
            {
                k: _clean(v)
                for k, v in value.items()
                if k not in OMIT
                and not k.startswith(("rendered_", "before_", "previous_"))
            },
        )
    if isinstance(value, list):
        return cast(T, [_clean(v) for v in value])
    return value


def _reject_number(value):
    raise ValueError(f"nonfinite {value}")


class TurnStream:
    """The live writer and offline exporter project the same committed events."""

    def __init__(self):
        self.identity = None
        self.setup = {}
        self.counts = Counter()
        self.manifest = {}
        self.segments = {}
        self.started = False
        self.schema = None

    def _generated_id(self, kind, identity):
        # Historical input already contains bare IDs. Only adapt values we add.
        return (
            identity.removeprefix(kind + "_")
            if self.schema == LEGACY_SCHEMA
            else identity
        )

    def _creation(self, seed, kind, key, *, created_tick):
        row = creation(seed, kind, key, created_tick=created_tick)
        row["id"] = self._generated_id(kind, row["id"])
        return row

    def _start(self, row):
        if self.setup:
            raise ValueError("multiple run starts")
        self.setup = _clean({k: row[k] for k in SETUP if k in row})
        scenario = row.get("scenario", "peninsula")
        if not isinstance(scenario, str):
            raise TypeError("scenario must be a string")
        self.setup["scenario"] = scenario
        # Controls, directions and lane assignments can change without
        # replacing a physical arm of the regional junction.
        plan = self.setup.get("plan", {})
        arms = plan.get("arms", [])
        if scenario == "lane_controls" or (
            scenario == "driving_rules" and self.setup.get("case") in ("exit", "turn")
        ):
            arms = ["bridge", "us101", "i280"]
        if arms:
            self.setup["junction"] = self._creation(
                row["seed"], "junction", "regional", created_tick=0
            )
            self.setup["segments"] = [
                {
                    **self._creation(
                        row["seed"], "segment", ("regional", arm), created_tick=0
                    ),
                    "arm": arm,
                }
                for arm in sorted(arms)
            ]
        for vehicle in self.setup.get("demand", []):
            if isinstance(vehicle, dict) and "slot" in vehicle:
                self.manifest[vehicle["slot"]] = vehicle

    def _project(self, row, event):
        state = _clean({k: row[k] for k in FIELDS[event] if k in row})
        required = {
            "tick_snapshot": ("vehicles",),
            "junction_frame": ("early", "late"),
            "driving_frame": ("left", "right"),
        }.get(event, ("reference",) if event.endswith("_tick") else ("sample",))
        if any(
            not isinstance(state.get(name), list if name == "vehicles" else dict)
            for name in required
        ):
            raise ValueError("missing or malformed simulation state")
        if event == "driving_frame":
            for arm in state.values():
                for vehicle in arm.get("vehicles", []):
                    original = self.manifest.get(vehicle["slot"])
                    if not original:
                        raise ValueError("missing driving slot in demand")
                    for key in ("id", "kind"):
                        if key in original:
                            vehicle[key] = original[key]
        return state

    def consume(self, row):
        if not isinstance(row, dict) or not recording_identity(row):
            raise ValueError("unsupported trace schema")
        event, tick, seed = row.get("event"), row.get("tick"), row.get("seed")
        if (
            type(tick) is not int
            or tick < 0
            or type(seed) is not int
            or not isinstance(event, str)
        ):
            raise ValueError("invalid simulation event, seed or turn")
        current = (seed, row.get("run_id"), row.get("session_id"), row.get("demo"))
        if self.identity is None:
            if event != "run_start":
                raise ValueError("trace must begin with run_start and canonical IDs")
            self.identity = current
            self.schema = row["schema"]
            self._start(row)
            return None
        if current != self.identity or row["schema"] != self.schema:
            raise ValueError("mixed trace identities")
        if event == "run_start":
            raise ValueError("multiple run starts")
        if event not in FIELDS:
            return None
        state = self._project(row, event)
        case = {
            k: row[k] for k in ("case", "feed", "percent", "policy_name") if k in row
        }
        key = (event, json_bytes(case), tick)
        sample = state.get("sample", state.get("early", {}))
        substep = sample.get("substep", row.get("sample_substep", self.counts[key]))
        if event == "driving_frame":
            step = row["driving"]["step"]
            rate = self.setup.get("steps_per_tick", 12)
            if type(step) is not int or step < 0 or type(rate) is not int or rate <= 0:
                raise ValueError("invalid driving step")
            substep = step % rate
        if type(substep) is not int or substep < 0:
            raise ValueError("invalid substep")
        self.counts[key] += 1
        # The initial layout is immutable within each trace. Store it once.
        result = {
            "schema": "citiesspire.turn.v1" if self.schema == LEGACY_SCHEMA else SCHEMA,
            "seed": seed,
            "scenario": self.setup["scenario"],
            "event": event,
            "tick": tick,
            "substep": substep,
            "case": case,
            "state": state,
        }
        if not self.started:
            result["setup"] = self.setup
            self.started = True
        roads = set(self.setup.get("lengths", {}))
        roads.update(state.get("built", []))
        result["road_ids"] = {
            name: self._generated_id("road", entity_id(seed, "road", name))
            for name in sorted(roads)
        }
        if event == "tick_snapshot":
            for link in state.get("roads", []):
                key = tuple(link)
                if key not in self.segments:
                    self.segments[key] = self._creation(
                        seed, "segment", key, created_tick=max(0, tick - 1)
                    )
            result["segments"] = [
                dict(self.segments[tuple(link)], link=link)
                for link in sorted(state.get("roads", []))
            ]
            for trip in state.get("arrivals", []):
                trip.update(created_tick=tick, created_substep=0)
        return result


def records(path):
    """Export a diagnostic run. Preserve actual substeps or use a turn-local ordinal."""
    turns = TurnStream()
    with Path(path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(
                    line, object_pairs_hook=unique_object, parse_constant=_reject_number
                )
                result = turns.consume(row)
                if result is not None:
                    yield result
            except (
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                RecursionError,
            ) as error:
                raise ValueError(f"line {line_number}: {error}") from error
    if not turns.started:
        raise ValueError("trace contains no supported committed samples")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    args = parser.parse_args()
    try:
        for record in records(args.trace):
            sys.stdout.buffer.write(json_bytes(record) + b"\n")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
