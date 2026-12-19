"""Local, flush-on-write JSONL traces for an explicitly constructed map window."""

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from corridor import on_road
from sim_identity import json_bytes
from trace_ids import SCHEMA, new_run_id, new_session_id, trace_identity
from turn_export import FIELDS, TurnStream


def vehicle_rows(sample, trips, previous=None, following=None, fraction: float = 0):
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
    """Exclusive diagnostic and turn files. IO failure disables tracing, never simulation."""

    def __init__(self, seed, demo, directory=None, session_id=None):
        if session_id is not None and not trace_identity(
            session_id, "session", legacy=False
        ):
            raise ValueError("Expected a canonical recording session ID")
        self.turns = TurnStream()
        self.turn_path = None
        self.turn_stream = None
        self.turn_error = None
        self.seed = seed
        self.demo = demo
        self.session_id = session_id or new_session_id()
        self.run_id = new_run_id()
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
        self._close_turns()
        if self.stream is not None:
            try:
                self.stream.close()
            except OSError:
                pass
        self.stream = None

    def _close_turns(self):
        if self.turn_stream is not None:
            try:
                self.turn_stream.close()
            except OSError as exc:
                self.turn_error = type(exc).__name__
            self.turn_stream = None

    def _emit_turn(self, encoded):
        """A turn write failure must not disable diagnostics or the live reader."""
        try:
            row = self.turns.consume(json.loads(encoded))
            if row is None:
                return
            if self.turn_stream is None:
                if self.path is None:
                    raise ValueError("Diagnostic trace path unavailable")
                self.turn_path = self.path.parent / "turns" / self.path.name
                self.turn_path.parent.mkdir(exist_ok=True)
                self.turn_stream = self.turn_path.open("xb")
            self.turn_stream.write(json_bytes(row) + b"\n")
            self.turn_stream.flush()
        except (
            OSError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            RecursionError,
        ) as exc:
            self.turn_error = type(exc).__name__
            self._close_turns()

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
            encoded = json.dumps(record, separators=(",", ":"), sort_keys=True)
            self.stream.write(encoded + "\n")
            self.stream.flush()
            self.sequence += 1
            if not self.turn_error and (event == "run_start" or event in FIELDS):
                self._emit_turn(encoded)
        except (OSError, ValueError) as error:
            self._failed(error)

    def finish(self, reason, tick, **payload):
        if self.closed:
            return
        self._close_turns()
        if self.turn_error:
            payload["turn_error"] = self.turn_error
        self.emit("run_end", tick, reason=reason, **payload)
        self.closed = True
        if self.stream is not None:
            try:
                self.stream.close()
            except OSError as error:
                self._failed(error)
            self.stream = None
