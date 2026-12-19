"""Immutable simulation inputs, extracted without replaying captured outputs."""

import json
from dataclasses import dataclass
from pathlib import Path

from run_trace import SCHEMA
from trace_ids import trace_identity
from traffic import RUN_LENGTH

MAX_TRACE_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True)
class ReplayCase:
    name: str
    seed: int
    scenario: str
    commands: tuple[tuple[int, str], ...]


def suite(seed=42) -> tuple[ReplayCase, ...]:
    """Commands apply after the named committed tick (zero means setup)."""
    freeway = ((0, "build_freeway"),)
    closure = ((12, "block_right"), (36, "clear_right"))
    roads = ((0, "build_surface"),) + freeway
    return (
        ReplayCase("Open lanes", seed, "blocked_lane", freeway),
        ReplayCase("Blocked lane", seed, "blocked_lane", freeway + closure),
        ReplayCase(
            "Early warning",
            seed,
            "last_exit",
            roads + (closure[0], (28, "warn"), closure[1]),
        ),
        ReplayCase(
            "Late warning",
            seed,
            "last_exit",
            roads + (closure[0], (32, "warn"), closure[1]),
        ),
    )


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate trace field")
        result[key] = value
    return result


def from_trace(path: Path) -> ReplayCase:
    """Accept one complete original demo run; retain only seed and inputs.

    Snapshot continuity establishes completeness. Warning report_tick is the
    actual delivered input, not the UI's mutable timing label. Other captured
    simulation outputs never become replay inputs.
    """
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_TRACE_BYTES + 1)
        if len(data) > MAX_TRACE_BYTES:
            raise ValueError("Trace exceeds input limit")
        raw = data.decode("utf-8")
        if not raw.endswith("\n"):
            raise ValueError("Unfinished trace line")
        rows = [
            json.loads(line, object_pairs_hook=_object) for line in raw.splitlines()
        ]
        return _extract(rows)
    except (
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        UnicodeError,
        RecursionError,
        json.JSONDecodeError,
    ) as error:
        raise ValueError("Invalid original demo trace") from error


def _extract(rows):
    if not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Empty or invalid trace")
    start, end = rows[0], rows[-1]
    scenario, seed = start["scenario"], start["seed"]
    if scenario not in ("blocked_lane", "last_exit") or type(seed) is not int:
        raise ValueError("Unsupported scenario or seed")
    for field in ("session_id", "run_id"):
        if not trace_identity(start[field]):
            raise ValueError("Invalid trace identity")
    if (
        start["event"] != "run_start"
        or start["tick"] != 0
        or start["run_length"] != RUN_LENGTH
        or end["event"] != "run_end"
        or end["reason"] != "complete"
        or end["tick"] != RUN_LENGTH
    ):
        raise ValueError("Trace must contain a complete run")
    roads = ["freeway"] if scenario == "blocked_lane" else ["freeway", "surface"]
    if start["built"] != roads:
        raise ValueError("Unexpected initial roads")
    commands = [(0, "build_surface")] if scenario == "last_exit" else []
    commands.append((0, "build_freeway"))
    committed = 0
    blocked = False
    report = None
    for sequence, row in enumerate(rows):
        if (
            row["schema"] != SCHEMA
            or type(row["sequence"]) is not int
            or row["sequence"] != sequence
            or any(
                row[field] != start[field]
                for field in ("seed", "run_id", "session_id", "demo")
            )
            or type(row["seed"]) is not int
            or type(row["tick"]) is not int
        ):
            raise ValueError("Inconsistent trace metadata")
        event, tick = row["event"], row["tick"]
        if event == "tick_snapshot":
            committed += 1
            if tick != committed or tick > RUN_LENGTH or row["built"] != roads:
                raise ValueError("Missing or invalid committed snapshot")
            if scenario == "last_exit":
                delivered = row["warning"]["report_tick"]
                if delivered is not None:
                    if (
                        type(delivered) is not int
                        or delivered not in (28, 32)
                        or delivered > tick
                        or (report is None and tick > delivered + 1)
                    ):
                        raise ValueError("Invalid warning delivery tick")
                    if report is not None and report != delivered:
                        raise ValueError("Warning input changed")
                    report = delivered
                elif report is not None:
                    raise ValueError("Warning input disappeared")
        elif tick != committed:
            raise ValueError("Event does not match committed tick")
        if event == "action":
            control = row["control"]
            if not isinstance(control, str):
                raise ValueError("Invalid action control")
            if control in ("block_right", "clear_right"):
                if scenario != "blocked_lane" or row["action"] != "toggle_lane":
                    raise ValueError("Unexpected lane input")
                requested = control == "block_right"
                if requested == blocked or tick == RUN_LENGTH:
                    raise ValueError("Invalid lane toggle")
                blocked = requested
                commands.append((tick, control))
            elif control.startswith("build_"):
                raise ValueError("Unexpected construction input")
            elif control == "warning_timing":
                if scenario != "last_exit" or row["action"] not in ("Early", "Late"):
                    raise ValueError("Invalid warning choice")
            elif control not in (
                "pause",
                "resume",
                "speed_1x",
                "speed_2x",
                "speed_4x",
                "slow_motion",
                "comparison",
                "close_inspector",
                "congestion",
                "inspect:freeway",
                "inspect:surface",
                "restart",
            ):
                raise ValueError("Unsupported action")
        elif event not in ("run_start", "run_end", "tick_snapshot", "auto_pause"):
            raise ValueError("Unknown trace event")
        if event in ("run_start", "run_end") and sequence not in (0, len(rows) - 1):
            raise ValueError("Multiple runs in trace")
    if committed != RUN_LENGTH:
        raise ValueError("Missing committed snapshots")
    if scenario == "last_exit":
        if report is None:
            raise ValueError("Missing delivered warning")
        commands.extend(((12, "block_right"), (36, "clear_right"), (report, "warn")))
    commands = tuple(sorted(commands, key=lambda command: command[0]))
    for case in suite(seed):
        if case.scenario == scenario and case.commands == commands:
            return case
    return ReplayCase("Custom trace", seed, scenario, commands)
