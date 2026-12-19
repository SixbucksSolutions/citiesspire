"""Replay input extraction uses disposable fixtures, never local playtests."""

import json
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4, uuid7

from replay_inputs import ReplayCase, from_trace, suite
from trace_ids import LEGACY_SCHEMA as SCHEMA

type JsonValue = (
    str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]
)


def fixture(case):
    common: dict[str, JsonValue] = {
        "schema": SCHEMA,
        "run_id": str(uuid4()),
        "session_id": str(uuid4()),
        "seed": case.seed,
        "demo": True,
    }
    roads: list[JsonValue] = (
        ["freeway"] if case.scenario == "blocked_lane" else ["freeway", "surface"]
    )
    rows: list[dict[str, JsonValue]] = [
        {
            "event": "run_start",
            "tick": 0,
            "scenario": case.scenario,
            "run_length": 60,
            "built": roads,
        }
    ]
    report = next((t for t, control in case.commands if control == "warn"), None)
    for tick in range(61):
        if tick:
            row: dict[str, JsonValue] = {
                "event": "tick_snapshot",
                "tick": tick,
                "built": roads,
            }
            if case.scenario == "last_exit":
                # Reports can arrive after a snapshot, becoming visible next tick.
                row["warning"] = {
                    "report_tick": report
                    if report is not None and tick > report
                    else None
                }
            rows.append(row)
        for t, control in case.commands:
            if (
                t == tick
                and control in ("block_right", "clear_right")
                and case.scenario == "blocked_lane"
            ):
                rows.append(
                    {
                        "event": "action",
                        "tick": tick,
                        "control": control,
                        "action": "toggle_lane",
                    }
                )
    rows.append({"event": "run_end", "tick": 60, "reason": "complete"})
    return [dict(common, **row, sequence=i) for i, row in enumerate(rows)]


class ReplayInputsTests(unittest.TestCase):
    def test_identity_versions_and_canonical_form(self):
        case = suite()[0]
        for session_factory in (uuid4, uuid7):
            for run_factory in (uuid4, uuid7):
                rows = fixture(case)
                session, run = str(session_factory()), str(run_factory())
                for row in rows:
                    row.update(session_id=session, run_id=run)
                self.assertEqual(self.read(rows).commands, case.commands)
                for field in ("session_id", "run_id"):
                    for row in rows:
                        value = row[field]
                        assert isinstance(value, str)
                        row[field] = value.upper()
                    with self.assertRaises(ValueError):
                        self.read(rows)
                    for row in rows:
                        row.update(session_id=session, run_id=run)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "trace.jsonl"

    def read(self, rows):
        self.path.write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
        )
        return from_trace(self.path)

    def test_canonical_cases_are_immutable_and_chronological(self):
        self.assertEqual(
            [c.name for c in suite()],
            ["Open lanes", "Blocked lane", "Early warning", "Late warning"],
        )
        for case in suite(91):
            self.assertEqual(case.seed, 91)
            self.assertEqual(
                list(case.commands), sorted(case.commands, key=lambda c: c[0])
            )
            with self.assertRaises(FrozenInstanceError):
                case.seed = 42  # pyright: ignore[reportAttributeAccessIssue] - intentional runtime validation

    def test_all_normal_scripts_match_suite(self):
        for case in suite():
            with self.subTest(case=case.name):
                self.assertEqual(self.read(fixture(case)), case)

    def test_original_demo_controllers_generate_accepted_complete_traces(self):
        from test_bridge import advance
        from test_incident_demo import HeadlessIncident
        from test_warning_demo import TestMap as HeadlessWarning

        for case in suite():
            with self.subTest(case=case.name):
                cls = (
                    HeadlessIncident
                    if case.scenario == "blocked_lane"
                    else HeadlessWarning
                )
                app = cls(self.path.parent)
                self.addCleanup(app.finish_trace, "window_close")
                if case.name == "Late warning":
                    app.act("Late")
                while app.city.tick < 60:
                    if app.clock.paused:
                        app.act(" ")
                    advance(app)
                    if case.name == "Blocked lane" and app.city.tick in (12, 36):
                        app.act("toggle_lane")
                assert app.trace is not None
                assert app.trace.path is not None
                self.assertEqual(from_trace(app.trace.path), case)

    def test_actual_toggle_inputs_and_fixed_custom_name(self):
        case = ReplayCase(
            "ignored",
            73,
            "blocked_lane",
            (
                (0, "build_freeway"),
                (8, "block_right"),
                (17, "clear_right"),
                (30, "block_right"),
            ),
        )
        self.assertEqual(
            self.read(fixture(case)),
            ReplayCase("Custom trace", 73, case.scenario, case.commands),
        )

    def test_warning_uses_delivery_not_selected_label_or_outputs(self):
        case = suite()[2]
        rows = fixture(case)
        rows.insert(
            1, dict(rows[0], event="action", control="warning_timing", action="Late")
        )
        for i, row in enumerate(rows):
            row["sequence"] = i
            row["vehicles"] = [{"untrusted": "ignored output"}]
        self.assertEqual(self.read(rows), case)

    def test_reject_incomplete_corrupt_or_mixed_runs(self):
        edits = [
            lambda r: r.pop(),
            lambda r: r.pop(5),
            lambda r: r[4].update(schema="unknown"),
            lambda r: r[4].update(run_id=str(uuid4())),
            lambda r: r[4].update(session_id=str(uuid4())),
            lambda r: r[4].update(seed=9),
            lambda r: r[4].update(tick=2),
            lambda r: r[0].update(run_length=59),
            lambda r: r[-1].update(reason="window_close"),
            lambda r: r[0].update(built=[]),
            lambda r: r[0].update(session_id=37),
        ]
        for edit in edits:
            rows = fixture(suite()[0])
            edit(rows)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.read(rows)

    def test_reject_missing_or_changed_actual_report(self):
        rows = fixture(suite()[2])
        warning = rows[29]["warning"]
        assert isinstance(warning, dict)
        warning["report_tick"] = None
        with self.assertRaises(ValueError):
            self.read(rows)
        for changed in (None, 31, True, 100):
            rows = fixture(suite()[2])
            warning = rows[-2]["warning"]
            assert isinstance(warning, dict)
            warning["report_tick"] = changed
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.read(rows)

    def test_reject_invalid_json_duplicate_keys_and_partial_line(self):
        for text in ('{"schema":1,"schema":2}\n', "{}", "not json\n", ""):
            self.path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(ValueError):
                from_trace(self.path)

    def test_reject_non_string_control_and_oversized_input(self):
        from unittest.mock import patch

        rows = fixture(suite()[1])
        next(row for row in rows if row["event"] == "action")["control"] = 5
        with self.assertRaises(ValueError):
            self.read(rows)
        with patch("replay_inputs.MAX_TRACE_BYTES", 12), self.assertRaises(ValueError):
            self.read(fixture(suite()[0]))


if __name__ == "__main__":
    unittest.main()
