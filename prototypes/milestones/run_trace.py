"""Local, flush-on-write JSONL traces for an explicitly constructed map window."""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from corridor import on_road

SCHEMA = "citiesspire.map-run.v1"


def vehicle_rows(sample, trips, previous=None, following=None, fraction=0):
    """Describe all active trips, including identities waiting beyond map edges."""
    departed = {trip.id for trip in sample.departures}
    rows = []
    for trip in trips:
        if trip.id in departed:
            continue
        row = dict(trip._asdict())
        entry = sample.bodies.get(trip.id)
        if entry:
            road, body = entry
            before = previous.bodies.get(trip.id) if previous else None
            after = following.bodies.get(trip.id) if following else None
            old_speed = before[1].speed if before else None
            shift = after[1].speed * fraction if after else 0
            lateral = getattr(body, "lateral", None)
            offset = lateral
            if lateral is not None:
                row.update(lane=body.lane, lateral=lateral)
                if following is not None:
                    target = after[1].lateral if after else lateral
                    offset = lateral + fraction * (target - lateral)
                    row["rendered_lateral"] = offset
            row.update(
                status="onmap",
                road=road,
                front=body.front,
                rear=body.rear,
                speed=body.speed,
                previous_substep_speed=old_speed,
                braking=body.speed < old_speed if old_speed is not None else None,
                entering_from=body.entering_from,
                front_xy=on_road(road, body.front, body.entering_from, lateral),
                rear_xy=on_road(road, body.rear, body.entering_from, lateral),
            )
            if following is not None:
                row.update(
                    rendered_front=body.front + shift,
                    rendered_rear=body.rear + shift,
                    rendered_front_xy=on_road(
                        road, body.front + shift, body.entering_from, offset
                    ),
                    rendered_rear_xy=on_road(
                        road, body.rear + shift, body.entering_from, offset
                    ),
                )
        else:
            row.update(
                status="offmap",
                road=trip.origin,
                front=None,
                rear=None,
                speed=0,
                entering_from=None,
                front_xy=None,
                rear_xy=None,
            )
        rows.append(row)
    return rows


def default_directory():
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "CitiesSpire" / "traces"
    state = os.environ.get("XDG_STATE_HOME")
    return (
        (Path(state) if state else Path.home() / ".local" / "state")
        / "CitiesSpire"
        / "traces"
    )


class RunTrace:
    """One exclusive file per run. IO failure disables tracing, never simulation."""

    def __init__(self, seed, demo, directory=None, session_id=None):
        self.seed = seed
        self.demo = demo
        self.run_id = str(uuid4())
        self.session_id = session_id or str(uuid4())
        self.path = None
        self.error = None
        self.closed = False
        self.sequence = 0
        self.started_ns = time.monotonic_ns()
        self.stream = None
        try:
            directory = (
                Path(directory) if directory is not None else default_directory()
            )
            directory.mkdir(parents=True, exist_ok=True)
            self.path = directory / f"{self.session_id}-{self.run_id}.jsonl"
            self.stream = self.path.open("x", encoding="utf-8", newline="\n")
        except (OSError, ValueError) as error:
            self._failed(error)

    def _failed(self, error):
        self.error = type(error).__name__
        if self.stream is not None:
            try:
                self.stream.close()
            except OSError:
                pass
        self.stream = None

    def emit(self, event, tick, **payload):
        if self.closed or self.stream is None:
            return
        record = {
            "schema": SCHEMA,
            "run_id": self.run_id,
            "session_id": self.session_id,
            "sequence": self.sequence,
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "elapsed_ns": time.monotonic_ns() - self.started_ns,
            "event": event,
            "tick": tick,
            "seed": self.seed,
            "demo": self.demo,
            **payload,
        }
        try:
            self.stream.write(
                json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n"
            )
            self.stream.flush()
            self.sequence += 1
        except (OSError, ValueError) as error:
            self._failed(error)

    def finish(self, reason, tick, **payload):
        if self.closed:
            return
        self.emit("run_end", tick, reason=reason, **payload)
        self.closed = True
        if self.stream is not None:
            try:
                self.stream.close()
            except OSError as error:
                self._failed(error)
            self.stream = None
