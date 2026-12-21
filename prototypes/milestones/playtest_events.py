"""Bounded, read-only checkpoints from one map window's local JSONL traces.

No trace prose is forwarded. Each poll keeps the last significant checkpoint
per run; incomplete lines remain unread until the writer flushes their LF.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

from busy_telemetry import safe_fields as busy_fields
from choice_telemetry import safe_fields
from click_trace import ClickReader
from client_telemetry import safe_fields as client_fields
from coverage_telemetry import safe_fields as coverage_fields
from diversion_telemetry import safe_fields as diversion_fields
from east_telemetry import safe_fields as east_fields
from fixture_telemetry import safe_fields as fixture_fields
from handoff_telemetry import safe_fields as handoff_fields
from intake_telemetry import safe_fields as intake_fields
from loop_telemetry import safe_fields as loop_fields
from native_commute_telemetry import safe_fields as native_commute_fields
from native_corridor_telemetry import safe_fields as native_corridor_fields
from native_day_telemetry import safe_fields as native_day_fields
from native_demand_telemetry import safe_fields as native_demand_fields
from native_handoff_telemetry import safe_fields as native_handoff_fields
from native_merge_telemetry import safe_fields as native_merge_fields
from native_peak_telemetry import safe_fields as native_peak_fields
from native_policy_telemetry import safe_fields as native_policy_fields
from native_queue_telemetry import safe_fields as native_queue_fields
from native_restore_telemetry import safe_fields as native_restore_fields
from native_route_telemetry import safe_fields as native_route_fields
from native_scaling_telemetry import safe_fields as native_scaling_fields
from native_telemetry import safe_fields as native_fields
from native_trace_telemetry import safe_fields as native_trace_fields
from native_trip_telemetry import safe_fields as native_trip_fields
from native_weave_telemetry import safe_fields as native_weave_fields
from oakland_telemetry import safe_fields as oakland_fields
from passing_telemetry import safe_fields as passing_fields
from sf_telemetry import safe_fields as sf_fields
from shore_telemetry import safe_fields as shore_fields
from spillback_telemetry import safe_fields as spillback_fields
from stream_telemetry import safe_fields as stream_fields
from trace_ids import recording_identity, trace_identity
from twoway_telemetry import safe_fields as twoway_fields
from weave_telemetry import safe_fields as weave_fields

MAX_LINE = 1024 * 1024
POLL_BYTES = 8 * MAX_LINE
ROADS = ("us101", "i280", "surface", "freeway", "bridge")


def _number(value: object) -> TypeGuard[int | float]:
    return (
        (type(value) is int or type(value) is float)
        and 0 <= value <= 1_000_000_000
        and math.isfinite(value)
    )


def _mapping(value):
    return value if isinstance(value, dict) else {}


@dataclass
class _Run:
    offset: int = 0
    dropping: bool = False
    sequence: int = -1
    started: bool = False
    traffic: bool = False
    ended: bool = False


class PlaytestReader:
    """Follow one typed session or a historical bare UUIDv4 or UUIDv7 recording.

    Fresh readers replay from the beginning. ``skip_history`` may be called
    once at attachment to consume existing complete records without emitting
    them. Deleted or unreadable files are harmless; files are never changed.
    """

    def __init__(self, directory: Path, session_id: str):
        if not trace_identity(session_id, "session"):
            raise ValueError(
                "Expected a session_ ID or a canonical legacy session UUID"
            )
        self.directory = Path(directory)
        self.session_id = session_id
        self._runs = {}
        self._skipped = False
        self._clicks = ClickReader(self.directory, session_id)

    def skip_history(self):
        if self._skipped:
            return
        self._skipped = True
        self._clicks.skip_history()
        # Drain the snapshot even if history exceeds one poll's IO budget.
        for path, run_id in self._files():
            try:
                limit = path.stat().st_size
                self._read(path, run_id, limit)
            except OSError:
                continue

    def _files(self):
        found = []
        try:
            for path in self.directory.glob(f"{self.session_id}-*.jsonl"):
                run_id = path.name[len(self.session_id) + 1 : -6]
                if (
                    trace_identity(run_id, "run", legacy="_" not in self.session_id)
                    and path.is_file()
                    and not path.is_symlink()
                ):
                    stat = path.stat()
                    # Windows exposes creation time as birthtime; ctime is now
                    # metadata-change time on newer Python versions.
                    created = getattr(stat, "st_birthtime_ns", stat.st_ctime_ns)
                    found.append((created, path.name, path, run_id))
        except OSError:
            pass
        return [(path, run_id) for _, _, path, run_id in sorted(found)]

    def remaining_clicks(self):
        return self._clicks.drain()

    def poll(self) -> list[str]:
        messages = self._clicks.poll()
        remaining = POLL_BYTES
        for path, run_id in self._files():
            if remaining <= 0:
                break
            latest, consumed = self._read(path, run_id, remaining)
            remaining -= consumed
            if latest:
                messages.append(latest)
        return messages

    def _read(self, path, run_id, budget):
        state = self._runs.setdefault(run_id, _Run())
        if state.ended:
            return None, 0
        latest = None
        consumed = 0
        try:
            with path.open("rb") as stream:
                stream.seek(state.offset)
                while consumed < budget:
                    line = stream.readline(min(MAX_LINE + 1, budget - consumed))
                    consumed += len(line)
                    if not line:
                        break
                    complete = line.endswith(b"\n")
                    if state.dropping or len(line) > MAX_LINE:
                        state.offset = stream.tell()
                        state.dropping = not complete
                        continue
                    if not complete:
                        # A budget boundary is not evidence of an oversized line.
                        break
                    state.offset = stream.tell()
                    try:
                        row = json.loads(line)
                    except ValueError, UnicodeError, RecursionError:
                        continue
                    message = self._checkpoint(row, run_id, state)
                    if message:
                        latest = message
        except OSError:
            pass
        return latest, consumed

    def _checkpoint(self, row, run_id, state):
        if not isinstance(row, dict) or state.ended:
            return None
        seq, tick = row.get("sequence"), row.get("tick")
        if (
            not recording_identity(row)
            or row.get("session_id") != self.session_id
            or row.get("run_id") != run_id
            or type(seq) is not int
            or not 0 <= seq <= 1_000_000_000
            or seq <= state.sequence
            or type(tick) is not int
            or not 0 <= tick <= 1_000_000_000
        ):
            return None
        state.sequence = seq
        shown = _mapping(row.get("displayed"))
        counts = _mapping(shown.get("crossed_by_kind"))
        traffic = [shown.get(key) for key in ("queued", "onmap", "offmap")]
        traffic += [counts.get(key) for key in ("car", "truck")]
        event = row.get("event")
        driving = _mapping(row.get("driving"))
        if driving.get("case") not in ("merge", "brake", "exit", "turn"):
            driving = {}
        moving_comparison = (
            event == "driving_frame"
            and _number(driving.get("step"))
            and driving["step"] > 0
        )
        lanes = _mapping(row.get("lanes"))
        moving_lanes = (
            event == "lane_frame"
            and _number(lanes.get("unfinished"))
            and lanes["unfinished"] > 0
        )
        road = _mapping(row.get("first_road"))
        moving_road = (
            event == "road_frame"
            and _number(road.get("unfinished"))
            and road["unfinished"] > 0
        )
        junction = _mapping(row.get("junction"))
        moving_pair = event == "junction_frame" and all(
            _number(junction.get(key)) and junction[key] > 0
            for key in ("early_unfinished", "late_unfinished")
        )
        state.traffic |= (
            (
                event
                in (
                    "signal_frame",
                    "crossing_frame",
                    "demand_frame",
                    "roadworks_frame",
                    "path_frame",
                    "street_frame",
                )
                and tick > 0
            )
            or moving_pair
            or moving_road
            or moving_lanes
            or moving_comparison
            or any(_number(value) and value > 0 for value in traffic)
        )
        day = _mapping(row.get("day"))
        day_report = day.get("direction") in ("west", "east") and day.get("period") in (
            "am",
            "pm",
            "day",
        )
        status = None
        shore = shore_fields(_mapping(row.get("shore")))
        if shore and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        intake = intake_fields(_mapping(row.get("intake")))
        if intake and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        fixtures = fixture_fields(_mapping(row.get("fixtures")))
        if (
            fixtures
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native = native_fields(_mapping(row.get("native_lab")))
        if native and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_commute = native_commute_fields(_mapping(row.get("native_commute")))
        if (
            native_commute
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_policy = native_policy_fields(_mapping(row.get("native_policy")))
        if (
            native_policy
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_trip = native_trip_fields(_mapping(row.get("native_trip")))
        if (
            native_trip
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_day = native_day_fields(_mapping(row.get("native_day")))
        if (
            native_day
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_peak = native_peak_fields(_mapping(row.get("native_peak")))
        if (
            native_peak
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_trace = native_trace_fields(_mapping(row.get("native_trace")))
        if (
            native_trace
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_scaling = native_scaling_fields(_mapping(row.get("native_scaling")))
        if (
            native_scaling
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_restore = native_restore_fields(_mapping(row.get("native_restore")))
        if (
            native_restore
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_corridor = native_corridor_fields(_mapping(row.get("native_corridor")))
        if (
            native_corridor
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_demand = native_demand_fields(_mapping(row.get("native_demand")))
        if (
            native_demand
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_handoff = native_handoff_fields(_mapping(row.get("native_handoff")))
        if (
            native_handoff
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        busy = busy_fields(_mapping(row.get("busy")))
        if busy and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        weave = weave_fields(_mapping(row.get("weave")))
        if weave and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        client = client_fields(_mapping(row.get("client")))
        if client and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        oakland = oakland_fields(_mapping(row.get("oakland")))
        if (
            oakland
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        sf = sf_fields(_mapping(row.get("sf")))
        if sf and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        twoway = twoway_fields(_mapping(row.get("twoway")))
        if twoway and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        diversion = diversion_fields(_mapping(row.get("diversion")))
        if (
            diversion
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        passing = passing_fields(_mapping(row.get("passing")))
        if (
            passing
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        handoff = handoff_fields(_mapping(row.get("handoff")))
        if (
            handoff
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        replay_stream = stream_fields(_mapping(row.get("stream")))
        if (
            replay_stream
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        coverage = coverage_fields(_mapping(row.get("coverage")))
        if (
            coverage
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        spillback = spillback_fields(_mapping(row.get("spillback")))
        if (
            spillback
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_route = native_route_fields(_mapping(row.get("native_route")))
        if (
            native_route
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_weave = native_weave_fields(_mapping(row.get("native_weave")))
        if (
            native_weave
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_merge = native_merge_fields(_mapping(row.get("native_merge")))
        if (
            native_merge
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        native_queue = native_queue_fields(_mapping(row.get("native_queue")))
        if (
            native_queue
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        loop = loop_fields(_mapping(row.get("loop")))
        if loop and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        east = east_fields(_mapping(row.get("east")))
        if east and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        choice = safe_fields(_mapping(row.get("choice")))
        if choice and event == "action" and row.get("control") in ("pause", "complete"):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        diamond = _mapping(row.get("diamond"))
        if (
            diamond
            and event == "action"
            and row.get("control") in ("pause", "complete")
        ):
            status = "complete" if row["control"] == "complete" else "paused"
            state.started = state.traffic = True
        if day_report and event == "action" and row.get("control") == "pause":
            status = "paused"
            state.started = state.traffic = True
        if status is not None:
            pass
        elif not state.started and (
            moving_pair
            or moving_road
            or moving_lanes
            or moving_comparison
            or (event == "tick_snapshot" and tick > 0)
        ):
            state.started = True
            status = "started"
        elif (
            tick > 0 or ((junction or road or lanes or driving) and state.started)
        ) and (
            (event == "action" and row.get("control") == "pause")
            or (
                event == "auto_pause"
                and row.get("reason")
                in (
                    "guided_tick_40",
                    "incident_place",
                    "incident_clear",
                    "warning_choice",
                    "warning_route",
                    "junction_guide",
                    "first_road_guide",
                    "lane_guide",
                    "driving_guide",
                )
                and row.get("demo") is True
            )
        ):
            status = "paused"
        elif event == "run_end":
            state.ended = True
            reason = row.get("reason")
            if reason == "complete":
                status = "complete"
            elif state.traffic and reason in ("restart", "window_close"):
                status = "restarted" if reason == "restart" else "closed"
        if status is None:
            return None
        parts = [f"session={self.session_id}", f"run={run_id}", status, f"tick={tick}"]
        if shore:
            parts.extend(f"shore_{key}={value}" for key, value in shore.items())
            return " ".join(parts)
        if intake:
            parts.extend(f"intake_{key}={value}" for key, value in intake.items())
        if fixtures:
            parts.extend(f"fixtures_{key}={value}" for key, value in fixtures.items())
            return " ".join(parts)
        if native:
            parts.extend(f"native_{key}={value}" for key, value in native.items())
            return " ".join(parts)
        if native_commute:
            parts.extend(
                f"native_commute_{key}={value}" for key, value in native_commute.items()
            )
            return " ".join(parts)
        if native_policy:
            parts.extend(
                f"native_policy_{key}={value}" for key, value in native_policy.items()
            )
            return " ".join(parts)
        if native_trip:
            parts.extend(
                f"native_trip_{key}={value}" for key, value in native_trip.items()
            )
            return " ".join(parts)
        if native_day:
            parts.extend(
                f"native_day_{key}={value}" for key, value in native_day.items()
            )
            return " ".join(parts)
        if native_peak:
            parts.extend(
                f"native_peak_{key}={value}" for key, value in native_peak.items()
            )
            return " ".join(parts)
        if native_trace:
            parts.extend(
                f"native_trace_{key}={value}" for key, value in native_trace.items()
            )
            return " ".join(parts)
        if native_scaling:
            parts.extend(
                f"native_scaling_{key}={value}" for key, value in native_scaling.items()
            )
            return " ".join(parts)
        if native_restore:
            parts.extend(
                f"native_restore_{key}={value}" for key, value in native_restore.items()
            )
            return " ".join(parts)
        if native_corridor:
            parts.extend(
                f"native_corridor_{key}={value}"
                for key, value in native_corridor.items()
            )
            return " ".join(parts)
        if native_demand:
            parts.extend(
                f"native_demand_{key}={value}" for key, value in native_demand.items()
            )
            return " ".join(parts)
        if native_handoff:
            parts.extend(
                f"native_handoff_{key}={value}" for key, value in native_handoff.items()
            )
            return " ".join(parts)
        if busy:
            parts.extend(f"busy_{key}={value}" for key, value in busy.items())
        if weave:
            parts.extend(f"weave_{key}={value}" for key, value in weave.items())
            return " ".join(parts)
        if client:
            parts.extend(f"client_{key}={value}" for key, value in client.items())
        if oakland:
            parts.extend(f"oakland_{key}={value}" for key, value in oakland.items())
        if sf:
            parts.extend(f"sf_{key}={value}" for key, value in sf.items())
        if twoway:
            parts.extend(f"twoway_{key}={value}" for key, value in twoway.items())
        if diversion:
            parts.extend(f"diversion_{key}={value}" for key, value in diversion.items())
        if passing:
            parts.extend(f"passing_{key}={value}" for key, value in passing.items())
            return " ".join(parts)
        if handoff:
            parts.extend(f"handoff_{key}={value}" for key, value in handoff.items())
            return " ".join(parts)
        if replay_stream:
            parts.extend(
                f"stream_{key}={value}" for key, value in replay_stream.items()
            )
            return " ".join(parts)
        if coverage:
            parts.extend(f"coverage_{key}={value}" for key, value in coverage.items())
            return " ".join(parts)
        if spillback:
            parts.extend(f"spillback_{key}={value}" for key, value in spillback.items())
            return " ".join(parts)
        if native_route:
            parts.extend(
                f"native_route_{key}={value}" for key, value in native_route.items()
            )
            return " ".join(parts)
        if native_weave:
            parts.extend(
                f"native_weave_{key}={value}" for key, value in native_weave.items()
            )
        if native_merge:
            parts.extend(
                f"native_merge_{key}={value}" for key, value in native_merge.items()
            )
            return " ".join(parts)
        if native_queue:
            parts.extend(
                f"native_queue_{key}={value}" for key, value in native_queue.items()
            )
            return " ".join(parts)
        if loop:
            parts.extend(f"loop_{key}={value}" for key, value in loop.items())
            return " ".join(parts)
        if east:
            parts.extend(f"east_{key}={value}" for key, value in east.items())
            return " ".join(parts)
        if choice:
            parts.extend(f"choice_{key}={value}" for key, value in choice.items())
            return " ".join(parts)
        if diamond:
            for key in (
                "applied",
                "preview",
                "slot",
                "complete",
                "completed",
                "unfinished",
                "unserved",
                "queued",
                "offmap",
                "detours",
                "counts_edited",
                "stock_final_travel",
                "edit_final_travel",
            ):
                if _number(diamond.get(key)):
                    parts.append(f"diamond_{key}={diamond[key]:g}")
            if diamond.get("route") in ("direct", "detour", "no_route"):
                parts.append(f"diamond_route={diamond['route']}")
            check = _mapping(row.get("check"))
            for key in ("matched", "total", "passed"):
                value = check.get(key)
                if type(value) is bool or _number(value):
                    parts.append(f"diamond_{key}={int(value)}")
            return " ".join(parts)
        if day_report:
            parts.extend(
                (f"day_direction={day['direction']}", f"day_period={day['period']}")
            )
            for key in (
                "west",
                "east",
                "second",
                "completed",
                "outside",
                "upstream",
                "downstream",
                "on_road",
                "count",
                "mean_minutes",
                "travel_seconds",
                "upstream_seconds",
                "downstream_seconds",
                "baseline_minutes",
            ):
                value = day.get(key)
                # Aggregate vehicle-seconds exceed ordinary UI counter bounds.
                # Keep the wider range exclusive to integer duration totals.
                if key in ("travel_seconds", "upstream_seconds", "downstream_seconds"):
                    if type(value) is int and 0 <= value <= 1_000_000_000_000:
                        parts.append(f"day_{key}={value}")
                elif _number(value):
                    parts.append(f"day_{key}={value:g}")
            check = _mapping(row.get("check"))
            for key in ("matched", "total"):
                if _number(check.get(key)):
                    parts.append(f"day_{key}={check[key]:g}")
            if type(check.get("passed")) is bool:
                parts.append(f"day_passed={int(check['passed'])}")
            return " ".join(parts)
        binding = _mapping(row.get("binding"))
        if binding.get("mode") in ("compare", "faults", "batch"):
            parts.append(f"binding_mode={binding['mode']}")
            for key in (
                "matched",
                "total",
                "cut",
                "first_change",
                "completed",
                "unfinished",
                "gainers",
                "losers",
                "ticks_gained",
                "ticks_lost",
                "passed",
                "cases",
                "sizes",
                "largest",
            ):
                if _number(binding.get(key)):
                    parts.append(f"binding_{key}={binding[key]:g}")
            for key in ("observer", "stock", "changed"):
                if binding.get(key) in ("surface", "freeway"):
                    parts.append(f"binding_{key}={binding[key]}")
            return " ".join(parts)
        street = _mapping(row.get("street"))
        if street.get("key") in ("base", "local", "wide", "custom"):
            parts.append(f"street_key={street['key']}")
            for key in (
                "bypass",
                "slot",
                "removed",
                "affected",
                "verified",
                "matched",
                "total",
            ):
                if _number(street.get(key)):
                    parts.append(f"street_{key}={street[key]:g}")
            for name in ("base", "current"):
                measures = _mapping(street.get(name))
                for key in (
                    "requested",
                    "completed",
                    "unfinished",
                    "unserved",
                    "waiting",
                    "queued",
                    "spillback",
                    "detours",
                    "replans",
                    "offmap",
                    "mean",
                    "probe_ticks",
                ):
                    if _number(measures.get(key)):
                        parts.append(f"{name}_{key}={measures[key]:g}")
            return " ".join(parts)
        path = _mapping(row.get("path"))
        if path.get("side") in ("south", "north"):
            parts.append(f"path_side={path['side']}")
            for key in ("applied", "bypass", "probe", "verified", "matched", "total"):
                if _number(path.get(key)):
                    parts.append(f"path_{key}={path[key]:g}")
            for name in ("base", "current"):
                measures = _mapping(path.get(name))
                for key in (
                    "requested",
                    "completed",
                    "unfinished",
                    "unserved",
                    "waiting",
                    "queued",
                    "spillback",
                    "detours",
                    "replans",
                    "offmap",
                    "mean",
                    "probe_ticks",
                    "probe_replan_tick",
                ):
                    if _number(measures.get(key)):
                        parts.append(f"{name}_{key}={measures[key]:g}")
                route = measures.get("probe_path")
                allowed = (
                    "s_in",
                    "n_in",
                    "e_in",
                    "w_in",
                    "s_out",
                    "n_out",
                    "e_out",
                    "w_out",
                    "ab",
                    "ba",
                    "west_loop",
                    "east_loop",
                )
                if (
                    isinstance(route, list)
                    and len(route) <= 16
                    and all(isinstance(k, str) and k in allowed for k in route)
                ):
                    parts.append(f"{name}_probe_path=" + (",".join(route) or "none"))
            return " ".join(parts)
        works = _mapping(row.get("roadworks"))
        if works.get("case") in ("open", "works", "verification"):
            parts.append(f"works_case={works['case']}")
            for key in (
                "seed",
                "slot",
                "closed",
                "capacity",
                "total",
                "matched",
                "workers",
            ):
                if _number(works.get(key)):
                    parts.append(f"works_{key}={works[key]:g}")
            for side in ("open", "current"):
                measures = _mapping(works.get(side))
                for key in (
                    "requested",
                    "completed",
                    "unfinished",
                    "unserved",
                    "rerouted",
                    "handed_off",
                    "blocked",
                    "blocked_ticks",
                    "entry",
                    "waiting",
                    "free_in",
                    "free_out",
                    "held_green",
                    "mean",
                    "gate",
                    "at_90",
                    "probe_ticks",
                ):
                    if _number(measures.get(key)):
                        parts.append(f"{side}_{key}={measures[key]:g}")
            return " ".join(parts)
        demand = _mapping(row.get("trip_demand"))
        if demand.get("case") in ("base", "jobs", "freight"):
            parts.append(f"demand_case={demand['case']}")
            if demand.get("purpose") in ("commute", "shop", "freight"):
                parts.append(f"demand_focus={demand['purpose']}")
            for key in ("slot", "seed", "checkpoint"):
                if _number(demand.get(key)):
                    parts.append(f"demand_{key}={demand[key]:g}")
            for label in ("base", "current"):
                for purpose in ("all", "commute", "shop", "freight"):
                    data = _mapping(_mapping(demand.get(label)).get(purpose))
                    for key in (
                        "requested",
                        "bay",
                        "gate",
                        "completed",
                        "unfinished",
                        "unserved",
                        "waiting",
                        "spillback",
                        "missed",
                        "mean",
                    ):
                        if _number(data.get(key)):
                            parts.append(f"{label}_{purpose}_{key}={data[key]:g}")
            return " ".join(parts)
        crossings = _mapping(row.get("crossings"))
        if crossings.get("case") in ("base", "wide", "gate"):
            parts.append(f"crossing_case={crossings['case']}")
            for key in ("requested", "focus", "checkpoint"):
                if _number(crossings.get(key)):
                    parts.append(f"crossing_{key}={crossings[key]:g}")
            for name in ("base", "current"):
                metrics = _mapping(crossings.get(name))
                for key in (
                    "completed",
                    "unfinished",
                    "unserved",
                    "entry",
                    "after",
                    "feeder",
                    "bay_queue",
                    "gate_queue",
                    "completed_at_90",
                    "entry_peak",
                    "after_peak",
                    "bay_trips",
                    "gate_trips",
                    "paired",
                    "mean",
                    "p95",
                    "focus_time",
                ):
                    if _number(metrics.get(key)):
                        parts.append(f"{name}_{key}={metrics[key]:g}")
            return " ".join(parts)
        signals = _mapping(row.get("signals"))
        if signals:
            for key in ("substep", "offset", "duration", "requested", "probe"):
                if _number(signals.get(key)):
                    parts.append(f"signal_{key}={signals[key]:g}")
            for name in ("auto", "current"):
                metrics = _mapping(signals.get(name))
                for key in (
                    "waiting",
                    "stops",
                    "spillback",
                    "completed",
                    "unfinished",
                    "queued",
                    "transfers",
                    "link_wait",
                    "south_wait",
                    "east_wait",
                    "probe_wait",
                ):
                    if _number(metrics.get(key)):
                        parts.append(f"{name}_{key}={metrics[key]:g}")
            return " ".join(parts)
        scaling = _mapping(row.get("scaling"))
        if scaling:
            for field in (
                "pairs",
                "workers",
                "peak_active",
                "completed",
                "successful",
                "requested",
                "transfers",
                "matched",
                "compared",
                "first_divergence",
                "median_ms",
                "p95_ms",
                "ticks_per_second",
                "missed_4x",
                "paced_1x",
                "paced_2x",
                "paced_4x",
            ):
                if _number(scaling.get(field)):
                    parts.append(f"scaling_{field}={scaling[field]:g}")
            return " ".join(parts)
        if driving:
            parts.append(f"driving_case={driving['case']}")
            for field in ("step", "horizon", "matched", "focus"):
                if _number(driving.get(field)):
                    parts.append(f"driving_{field}={driving[field]:g}")
            for side in ("left", "right"):
                arm = _mapping(driving.get(side))
                for field in (
                    "queued",
                    "peak",
                    "min_gap",
                    "stopped_slide",
                    "over_budget",
                    "missed",
                    "successful",
                    "waiting",
                    "owner",
                ):
                    if _number(arm.get(field)):
                        parts.append(f"{side}_{field}={arm[field]:g}")
                if type(arm.get("blocked")) is bool:
                    parts.append(f"{side}_blocked={int(arm['blocked'])}")
            return " ".join(parts)
        if lanes:
            fields = (
                "completed",
                "successful",
                "unfinished",
                "unserved",
                "missed",
                "waiting",
                "spillback",
                "peak",
                "stops",
                "yields",
            )
            for key in fields + (
                "substep",
                "requested",
                "blocked",
                "late",
                "spilling",
                "queued",
                "owner",
                "closed",
                "probe_in",
                "probe_out",
            ):
                if _number(lanes.get(key)):
                    parts.append(f"lane_{key}={lanes[key]:g}")
            if lanes.get("probe_route") in ("to_i280", "to_us101"):
                parts.append(f"lane_probe_route={lanes['probe_route']}")
            before = _mapping(lanes.get("before"))
            for key in fields:
                if _number(before.get(key)):
                    parts.append(f"lane_before_{key}={before[key]:g}")
            return " ".join(parts)
        if road:
            for key in (
                "substep",
                "initial_blockage",
                "blocked",
                "one_space",
                "arms",
                "routes",
                "requested",
                "completed",
                "cars",
                "trucks",
                "unfinished",
                "unserved",
                "queued",
                "waiting",
                "locked",
                "owner",
                "before_completed",
                "before_unfinished",
                "before_unserved",
                "before_waiting",
                "peak",
                "before_peak",
                "tracked",
            ):
                if _number(road.get(key)):
                    parts.append(f"road_{key}={road[key]:g}")
            if "groups" in road:
                allowed = road.get("allowed")
                if (
                    isinstance(allowed, list)
                    and len(allowed) <= 4
                    and all(
                        key in ("us101", "i280", "to_us101", "to_i280")
                        for key in allowed
                    )
                ):
                    parts.append("road_allowed=" + (",".join(allowed) or "none"))
                for name in ("north_car", "north_truck", "south_car", "south_truck"):
                    group = _mapping(_mapping(road["groups"]).get(name))
                    for field in ("completed", "unserved", "peak", "waiting"):
                        if _number(group.get(field)):
                            parts.append(f"{name}_{field}={group[field]:g}")
            return " ".join(parts)
        if junction:
            fields = ["substep", "initial_blockage", "blocked"]
            for side in ("early", "late"):
                fields.extend(
                    f"{side}_{key}"
                    for key in (
                        "waiting",
                        "queued",
                        "completed",
                        "unfinished",
                        "missed",
                        "x",
                        "y",
                    )
                )
            for key in fields:
                if _number(junction.get(key)):
                    parts.append(f"junction_{key}={junction[key]:g}")
            return " ".join(parts)
        connected = _mapping(row.get("connected"))
        if connected:
            for field in (
                "actuated",
                "probe_slot",
                "seed",
                "percent",
                "matched_ticks",
                "total_ticks",
                "paired",
                "unfinished",
                "crowd_delay",
                "city_delay",
                "crowd_diverted",
                "city_diverted",
                "faster",
                "slower",
                "ticks_gained",
                "ticks_lost",
                "incidents",
                "monthly",
                "credits_per_tick",
            ):
                if _number(connected.get(field)):
                    parts.append(f"connected_{field}={connected[field]:g}")
            for field in ("net_ticks", "probe_net_ticks"):
                net = connected.get(field)
                if (type(net) is float or type(net) is int) and _number(abs(net)):
                    parts.append(f"connected_{field}={net:g}")
            return " ".join(parts)
        adoption = _mapping(row.get("adoption"))
        if adoption:
            if _number(row.get("seed")):
                parts.append(f"adoption_seed={row['seed']:g}")
            parts.extend(_guidance_fields(adoption))
            return " ".join(parts)
        policy = _mapping(row.get("policy"))
        if policy:
            for key in (
                "surface_limit",
                "completed",
                "changed",
                "unfinished",
                "gainers",
                "losers",
                "ticks_gained",
                "ticks_lost",
                "matched_ticks",
                "total_ticks",
            ):
                if _number(policy.get(key)):
                    parts.append(f"policy_{key}={policy[key]:g}")
            for key in ("stock_route", "candidate_route"):
                if policy.get(key) in ("surface", "freeway"):
                    parts.append(f"policy_{key}={policy[key]}")
            return " ".join(parts)
        replay = _mapping(row.get("replay"))
        if replay:
            for field in (
                "workers",
                "cases",
                "matched_ticks",
                "total_ticks",
                "first_divergence",
                "worst_one_ms",
                "worst_many_ms",
            ):
                if _number(replay.get(field)):
                    parts.append(f"replay_{field}={replay[field]:g}")
            return " ".join(parts)
        warning = _mapping(shown.get("warning"))
        if warning:
            parts.extend(_trip_fields(warning, "trip"))
        incident = _mapping(shown.get("incident"))
        if type(incident.get("blocked")) is bool:
            parts.append("finish_line=bridge_entry")
            parts.append(
                "right_lane=blocked" if incident["blocked"] else "right_lane=open"
            )
            if _number(incident.get("merges")):
                parts.append(f"merges={incident['merges']:g}")
            wait = _mapping(shown.get("road_stats")).get("wait")
            if _number(wait):
                parts.append(f"stopped_vehicle_ticks={wait:.1f}")
        for key in ("queued", "onmap", "offmap", "peak_queue"):
            if _number(shown.get(key)):
                parts.append(f"{key}={shown[key]:g}")
        for kind in ("car", "truck"):
            if _number(counts.get(kind)):
                parts.append(f"crossed_{kind}={counts[kind]:g}")
        stats = _mapping(shown.get("road_stats"))
        roads = _mapping(stats.get("roads"))
        for road in ROADS:
            reading = _mapping(roads.get(road))
            stopped, onmap = reading.get("stopped"), reading.get("onmap")
            if _number(stopped) and _number(onmap) and stopped <= onmap:
                parts.append(f"{road}_stopped/onmap={stopped:g}/{onmap:g}")
        comparison = _mapping(row.get("comparison"))
        if status == "complete" and comparison.get("complete") is True:
            if comparison.get("matched") is True:
                parts.extend(
                    _trip_fields(_mapping(comparison.get("reference_trip")), "previous")
                )
                for side in ("baseline", "current"):
                    at_36 = _mapping(comparison.get(f"incident_{side}")).get("at_36")
                    if _number(at_36):
                        parts.append(f"{side}_at_36={at_36:g}")
                for key in ("wait", "completed"):
                    before = _mapping(comparison.get("baseline")).get(key)
                    after = _mapping(comparison.get("current")).get(key)
                    if _number(before) and _number(after):
                        parts.extend(
                            (f"baseline_{key}={before:g}", f"current_{key}={after:g}")
                        )
            elif comparison.get("matched") is False and isinstance(
                comparison.get("baseline"), dict
            ):
                parts.append("comparison=mismatched")
        return " ".join(parts)


def _guidance_fields(result):
    summary = _mapping(result.get("summary"))
    for key in ("matched_ticks", "total_ticks", "common_completed"):
        if _number(summary.get(key)):
            yield f"adoption_{key}={summary[key]:g}"
    rows = result.get("runs")
    if (
        not isinstance(rows, list)
        or len(rows) != 3
        or not _number(summary.get("common_completed"))
    ):
        return
    totals = summary.get("common_saved")
    for i, level in enumerate((0, 30, 100)):
        row = _mapping(rows[i])
        if row.get("percent") != level:
            continue
        for key in ("eligible", "guided", "warned", "diverted"):
            if _number(row.get(key)):
                yield f"adoption{level}_{key}={row[key]:g}"
        if isinstance(totals, list) and len(totals) == 3:
            value = totals[i]
            if type(value) in (int, float) and _number(abs(value)):
                yield f"adoption{level}_net_ticks_saved={value:g}"


def _trip_fields(trip, prefix):
    for key in ("slot", "report_tick", "fork_tick", "bridge_tick", "travel_ticks"):
        if _number(trip.get(key)):
            yield f"{prefix}_{key}={trip[key]:g}"
    for key, choices in (
        ("route", ("surface", "freeway")),
        ("timing", ("Early", "Late")),
    ):
        if trip.get(key) in choices:
            yield f"{prefix}_{key}={trip[key]}"
