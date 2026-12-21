"""Opted-in, bounded local click records, independent of simulation traces."""

import json
import os
from pathlib import Path

from busy_telemetry import KEYS as BUSY_KEYS
from busy_telemetry import valid_field as busy_valid_field
from choice_telemetry import NUMBERS, valid_field
from click_labels import ACTIONS, DEMOS, SURFACES
from client_telemetry import KEYS as CLIENT_KEYS
from client_telemetry import valid_field as client_valid_field
from coverage_telemetry import valid_field as coverage_valid_field
from diversion_telemetry import KEYS as DIVERSION_KEYS
from diversion_telemetry import valid_field as diversion_valid_field
from east_telemetry import KEYS as EAST_KEYS
from east_telemetry import valid_field as east_valid_field
from fixture_telemetry import KEYS as FIXTURE_KEYS
from fixture_telemetry import valid_field as fixture_valid_field
from handoff_telemetry import KEYS as HANDOFF_KEYS
from handoff_telemetry import valid_field as handoff_valid_field
from intake_telemetry import KEYS as INTAKE_KEYS
from intake_telemetry import valid_field as intake_valid_field
from loop_telemetry import KEYS as LOOP_KEYS
from loop_telemetry import valid_field as loop_valid_field
from native_commute_telemetry import valid_field as native_commute_valid_field
from native_corridor_telemetry import valid_field as native_corridor_valid_field
from native_day_telemetry import valid_field as native_day_valid_field
from native_demand_telemetry import valid_field as native_demand_valid_field
from native_handoff_telemetry import valid_field as native_handoff_valid_field
from native_merge_telemetry import KEYS as NATIVE_MERGE_KEYS
from native_merge_telemetry import valid_field as native_merge_valid_field
from native_peak_telemetry import valid_field as native_peak_valid_field
from native_policy_telemetry import valid_field as native_policy_valid_field
from native_queue_telemetry import KEYS as NATIVE_QUEUE_KEYS
from native_queue_telemetry import valid_field as native_queue_valid_field
from native_restore_telemetry import valid_field as native_restore_valid_field
from native_route_telemetry import KEYS as NATIVE_ROUTE_KEYS
from native_route_telemetry import valid_field as native_route_valid_field
from native_scaling_telemetry import valid_field as native_scaling_valid_field
from native_telemetry import KEYS as NATIVE_KEYS
from native_telemetry import valid_field as native_valid_field
from native_trace_telemetry import valid_field as native_trace_valid_field
from native_trip_telemetry import valid_field as native_trip_valid_field
from native_weave_telemetry import KEYS as NATIVE_WEAVE_KEYS
from native_weave_telemetry import valid_field as native_weave_valid_field
from oakland_telemetry import KEYS as OAKLAND_KEYS
from oakland_telemetry import valid_field as oakland_valid_field
from passing_telemetry import KEYS as PASSING_KEYS
from passing_telemetry import valid_field as passing_valid_field
from sf_telemetry import KEYS as SF_KEYS
from sf_telemetry import valid_field as sf_valid_field
from shore_telemetry import KEYS as SHORE_KEYS
from shore_telemetry import valid_field as shore_valid_field
from spillback_telemetry import valid_field as spillback_valid_field
from stream_telemetry import valid_field as stream_valid_field
from trace_ids import trace_identity
from twoway_telemetry import KEYS as TWOWAY_KEYS
from twoway_telemetry import valid_field as twoway_valid_field
from weave_telemetry import KEYS as WEAVE_KEYS
from weave_telemetry import valid_field as weave_valid_field

SCHEMA = "citiesspire.click.v1"
MAX_LINE = 4096
POLL_BYTES = 64 * 1024
MAX_CLICKS = 64
STATE_KEYS = frozenset(
    [
        "mode",
        *EAST_KEYS,
        *LOOP_KEYS,
        *WEAVE_KEYS,
        *BUSY_KEYS,
        *NATIVE_KEYS,
        *NATIVE_QUEUE_KEYS,
        *NATIVE_MERGE_KEYS,
        *NATIVE_WEAVE_KEYS,
        *NATIVE_ROUTE_KEYS,
        *HANDOFF_KEYS,
        *PASSING_KEYS,
        *DIVERSION_KEYS,
        *TWOWAY_KEYS,
        *SF_KEYS,
        *CLIENT_KEYS,
        *FIXTURE_KEYS,
        *INTAKE_KEYS,
        *SHORE_KEYS,
        *NUMBERS,
        "tick",
        "west",
        "east",
        "direction",
        "period",
        "slot",
        "speed",
        "preview",
        "bypass",
        "running",
        "complete",
        "selected",
        "removed",
        "unserved",
        "affected",
        "queued",
        "applied",
        "seed",
        "verified",
        "case",
        "plan",
        "side",
        "parcel",
        "detours",
    ]
)
FIELDS = frozenset(
    [
        "schema",
        "session_id",
        "run_id",
        "sequence",
        "demo",
        "surface",
        "button",
        "x",
        "y",
        "action",
        "state",
    ]
)


def _integer(value, maximum=1_000_000_000):
    return type(value) is int and 0 <= value <= maximum


def _safe_path(path: Path):
    # Refuse symlink/junction ancestors as well as the final file. This is a
    # private profile log, never an arbitrary destination supplied by a click.
    return all(
        not item.is_symlink() and not item.is_junction()
        for item in (path, *path.parents)
    )


def _valid(row, session_id):
    if not isinstance(row, dict) or set(row) != FIELDS:
        return False
    if (
        row["schema"] != SCHEMA
        or row["session_id"] != session_id
        or not trace_identity(row["session_id"], "session", legacy=False)
        or not trace_identity(row["run_id"], "run", legacy=False)
        or not _integer(row["sequence"])
        or not isinstance(row["demo"], str)
        or row["demo"] not in DEMOS
        or not isinstance(row["surface"], str)
        or row["surface"] not in SURFACES
        or not isinstance(row["action"], str)
        or row["action"] not in ACTIONS
        or type(row["button"]) is not int
        or row["button"] not in (1, 2, 3)
        or not _integer(row["x"], 8192)
        or not _integer(row["y"], 8192)
    ):
        return False
    state = row["state"]
    if row["demo"] == "native_commute":
        return isinstance(state, dict) and all(
            native_commute_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_policy":
        return isinstance(state, dict) and all(
            native_policy_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_trip":
        return isinstance(state, dict) and all(
            native_trip_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_day":
        return isinstance(state, dict) and all(
            native_day_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_peak":
        return isinstance(state, dict) and all(
            native_peak_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_trace":
        return isinstance(state, dict) and all(
            native_trace_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_scaling":
        return isinstance(state, dict) and all(
            native_scaling_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_restore":
        return isinstance(state, dict) and all(
            native_restore_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_corridor":
        return isinstance(state, dict) and all(
            native_corridor_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_demand":
        return isinstance(state, dict) and all(
            native_demand_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "native_handoff":
        return isinstance(state, dict) and all(
            native_handoff_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "stream":
        return isinstance(state, dict) and all(
            stream_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "coverage":
        return isinstance(state, dict) and all(
            coverage_valid_field(k, v) for k, v in state.items()
        )
    if row["demo"] == "spillback":
        return isinstance(state, dict) and all(
            spillback_valid_field(k, v) for k, v in state.items()
        )
    allowed = OAKLAND_KEYS if row["demo"] == "oakland" else STATE_KEYS
    if not isinstance(state, dict) or not set(state) <= allowed:
        return False
    if row["demo"] == "client":
        return all(client_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "oakland":
        return all(oakland_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "sf":
        return all(sf_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "twoway":
        return all(twoway_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "diversion":
        return all(diversion_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "passing":
        return all(passing_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "handoff":
        return all(handoff_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "native_route":
        return all(native_route_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "native_weave":
        return all(native_weave_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "native_merge":
        return all(native_merge_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "native_queue":
        return all(native_queue_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "native":
        return all(native_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "shore":
        return all(shore_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "intake":
        return all(intake_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "fixtures":
        return all(fixture_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "busy":
        return all(busy_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "weave":
        return all(weave_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "loop":
        return all(loop_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "east":
        return all(east_valid_field(key, value) for key, value in state.items())
    if row["demo"] == "choice":
        return all(
            valid_field(key, value)
            if key in NUMBERS or key == "mode"
            else _integer(value)
            for key, value in state.items()
        )
    return all(
        (isinstance(value, str) and value in ("base", "local", "wide", "custom"))
        if key == "plan"
        else (isinstance(value, str) and value in ("north", "south"))
        if key == "side"
        else _integer(value)
        for key, value in state.items()
    )


class ClickLog:
    """One writer per fresh session; collisions disable logging, never append.

    Each emit opens/closes its own append handle. Errors disable this writer
    rather than retrying an uncertain write or changing the product action.
    """

    def __init__(self, directory: Path, session_id: str):
        self.session_id = session_id
        self.path = Path(directory) / "clicks" / f"{session_id}.jsonl"
        self.sequence = 0
        self._identity = None
        self._disabled = not trace_identity(session_id, "session", legacy=False)
        if self._disabled:
            return
        try:
            if not _safe_path(self.path):
                self._disabled = True
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not _safe_path(self.path):
                self._disabled = True
                return
            with self.path.open("xb") as stream:
                stat = os.fstat(stream.fileno())
                self._identity = (stat.st_dev, stat.st_ino)
        except OSError:
            self._disabled = True

    def emit(
        self,
        *,
        run_id: str,
        demo: str,
        surface: str,
        button: int,
        x: int,
        y: int,
        action: str,
        state: dict,
    ):
        if self._disabled:
            return
        row = {
            "schema": SCHEMA,
            "session_id": self.session_id,
            "run_id": run_id,
            "sequence": self.sequence,
            "demo": demo,
            "surface": surface,
            "button": button,
            "x": x,
            "y": y,
            "action": action,
            "state": state,
        }
        if not _valid(row, self.session_id):
            return
        line = (json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n").encode()
        if len(line) > MAX_LINE:
            return
        try:
            if not _safe_path(self.path):
                self._disabled = True
                return
            # No O_CREAT: deleted/replaced logs are never recreated or adopted.
            fd = os.open(
                self.path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0)
            )
            with os.fdopen(fd, "ab", buffering=0) as stream:
                stat = os.fstat(stream.fileno())
                if (stat.st_dev, stat.st_ino) != self._identity or not _safe_path(
                    self.path
                ):
                    self._disabled = True
                    return
                if stream.write(line) != len(line):
                    self._disabled = True
                    return
            self.sequence += 1
        except OSError:
            self._disabled = True


class ClickReader:
    """Read every validated press in file order, with bounded IO and messages."""

    def __init__(self, directory: Path, session_id: str):
        self.session_id = session_id
        self.path = Path(directory) / "clicks" / f"{session_id}.jsonl"
        self.offset = 0
        self.sequence = -1
        self._pending = b""
        self._dropping = False
        self._skipped = False

    def skip_history(self):
        if self._skipped:
            return
        self._skipped = True
        try:
            if (
                not trace_identity(self.session_id, "session", legacy=False)
                or not _safe_path(self.path)
                or not self.path.is_file()
            ):
                return
            # Skip the complete prefix in constant bounded IO. A partial final
            # record remains unread until its newline, like ordinary traces.
            with self.path.open("rb") as stream:
                size = stream.seek(0, 2)
                stream.seek(max(0, size - MAX_LINE - 1))
                tail = stream.read(MAX_LINE + 1)
                last = tail.rfind(b"\n")
                self.offset = size - len(tail) + last + 1
                self._dropping = last < 0 and size > MAX_LINE
        except OSError:
            pass

    def drain(self):
        """Read outstanding batches only up to the closing file size."""
        try:
            if not trace_identity(
                self.session_id, "session", legacy=False
            ) or not _safe_path(self.path):
                return
            limit = self.path.stat().st_size
        except OSError:
            return
        while self.offset < limit:
            old = self.offset
            yield from self.poll(limit=limit)
            if self.offset <= old:
                return

    def poll(self, *, limit: int | None = None) -> list[str]:
        rows = []
        consumed = 0
        budget = POLL_BYTES if limit is None else min(POLL_BYTES, limit - self.offset)
        try:
            if (
                not trace_identity(self.session_id, "session", legacy=False)
                or not _safe_path(self.path)
                or not self.path.is_file()
            ):
                return []
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                while consumed < budget and len(rows) < MAX_CLICKS:
                    part = stream.readline(min(MAX_LINE + 1, budget - consumed))
                    if not part:
                        break
                    consumed += len(part)
                    self.offset = stream.tell()
                    complete = part.endswith(b"\n")
                    if self._dropping or len(self._pending) + len(part) > MAX_LINE:
                        self._pending = b""
                        self._dropping = not complete
                        continue
                    self._pending += part
                    if not complete:
                        continue
                    line, self._pending = self._pending, b""
                    try:
                        row = json.loads(line)
                    except ValueError, UnicodeError, RecursionError:
                        continue
                    if _valid(row, self.session_id) and row["sequence"] > self.sequence:
                        self.sequence = row["sequence"]
                        rows.append(row)
        except OSError:
            pass
        messages: list[str] = []
        group: list[str] = []
        run_id = None
        for row in rows:
            if group and (row["run_id"] != run_id or len(group) == 8):
                messages.append(self._message(run_id, group))
                group = []
            run_id = row["run_id"]
            state = ",".join(
                f"{key}={value}" for key, value in sorted(row["state"].items())
            )
            group.append(
                f"#{row['sequence']} button={row['button']} x={row['x']} y={row['y']} "
                f"demo={row['demo']} surface={row['surface']} action={row['action']}"
                + (f" state=({state})" if state else " state=()")
            )
        if group:
            messages.append(self._message(run_id, group))
        return messages

    def _message(self, run_id, group):
        return f"session={self.session_id} run={run_id} clicks " + "; ".join(group)
