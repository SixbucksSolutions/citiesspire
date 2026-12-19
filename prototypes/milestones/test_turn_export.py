"""Offline deterministic export contract."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import UUID

from run_trace import RunTrace
from sim_identity import json_bytes
from test_bridge import advance
from test_incident_demo import HeadlessIncident
from traffic import SECOND_NS
from turn_export import records


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "trace.jsonl"

    def write(self, rows):
        base = {
            "schema": "citiesspire.map-run.v1",
            "seed": 42,
            "tick": 1,
            "run_id": "00000000-0000-4000-8000-000000000001",
            "session_id": "00000000-0000-7000-8000-000000000002",
        }
        self.path.write_text(
            "".join(json.dumps(base | row) + "\n" for row in rows), encoding="utf-8"
        )

    def test_versioned_identity_schema_and_legacy_projection(self):
        from trace_ids import new_run_id, new_session_id
        from turn_export import TurnStream

        for schema in ("citiesspire.map-run.v1", "citiesspire.map-run.v2"):
            session, run = new_session_id(), new_run_id()
            if schema.endswith("v1"):
                session, run = session.split("_", 1)[1], run.split("_", 1)[1]
            start = {
                "schema": schema,
                "session_id": session,
                "run_id": run,
                "event": "run_start",
                "tick": 0,
                "seed": 42,
                "lengths": {"bridge": 10},
                "plan": {"arms": ["bridge"]},
            }
            stream = TurnStream()
            stream.consume(start)
            sample = {"label": "garage_00000000-0000-4000-8000-000000000001"}
            row = stream.consume(dict(start, event="road_frame", tick=1, sample=sample))
            assert row is not None
            self.assertEqual(row["state"]["sample"], sample)
            self.assertEqual(row["schema"], schema.replace("map-run", "turn"))
            road = row["road_ids"]["bridge"]
            junction = row["setup"]["junction"]["id"]
            self.assertEqual("_" in road, schema.endswith("v2"))
            self.assertEqual("_" in junction, schema.endswith("v2"))
            with self.assertRaises(ValueError):
                stream.consume(
                    dict(
                        start,
                        schema=(
                            "citiesspire.map-run.v2"
                            if schema.endswith("v1")
                            else "citiesspire.map-run.v1"
                        ),
                    )
                )
        for session, run in (
            (new_run_id(), new_run_id()),
            (new_session_id(), new_session_id()),
            (new_session_id().upper(), new_run_id()),
            (new_session_id().split("_", 1)[1], new_run_id()),
        ):
            with self.assertRaises(ValueError):
                TurnStream().consume(
                    {
                        "schema": "citiesspire.map-run.v2",
                        "session_id": session,
                        "run_id": run,
                        "event": "run_start",
                        "tick": 0,
                        "seed": 42,
                    }
                )

    def test_deterministic_cli_and_exclusions(self):
        self.write(
            [
                {
                    "event": "run_start",
                    "scenario": "first_road",
                    "demand": [],
                    "lengths": {"a": 100},
                    "previous_plan": {"noise": 1},
                },
                {
                    "event": "road_frame",
                    "sample": {
                        "vehicles": [
                            {
                                "id": "vehicle-uuid",
                                "speed": 3,
                                "rendered_front": 9,
                                "previous_substep_speed": 2,
                            }
                        ],
                        "substep": 1,
                    },
                    "timestamp_utc": "today",
                    "displayed": {"x": 1},
                },
                {"event": "action", "control": "camera"},
            ]
        )
        result = list(records(self.path))
        self.assertEqual(
            result[0]["state"]["sample"]["vehicles"],
            [{"id": "vehicle-uuid", "speed": 3}],
        )
        self.assertEqual(set(result[0]["road_ids"]), {"a"})
        command = [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("turn_export.py")),
            str(self.path),
        ]
        first = subprocess.check_output(command)
        self.assertEqual(first, subprocess.check_output(command))
        self.assertEqual(first, json_bytes(result[0]) + b"\n")
        self.assertEqual(result[0]["substep"], 1)
        self.assertEqual(result[0]["seed"], 42)
        self.assertEqual(result[0]["setup"]["scenario"], "first_road")

    def test_identity_metadata_changes_do_not_change_export(self):
        rows = [
            {"event": "run_start", "scenario": "first_road", "lengths": {"a": 100}},
            {"event": "road_frame", "sample": {"substep": 7, "vehicles": []}},
        ]
        self.write(rows)
        original = list(records(self.path))
        self.write(
            [
                row
                | {
                    "run_id": "00000000-0000-4000-8000-000000000009",
                    "timestamp_utc": "different",
                }
                for row in rows
            ]
        )
        self.assertEqual(original, list(records(self.path)))
        self.write([rows[0], rows[1] | {"seed": 43}])
        with self.assertRaisesRegex(ValueError, "mixed trace"):
            list(records(self.path))

    def test_live_turn_bytes_ignore_clock_speed_pauses_and_view_state(self):
        results = []
        for speed in (1, 4):
            app = HeadlessIncident(self.path.parent)
            try:
                app.act("1" if speed == 1 else "3")
                app.act(" ")
                for _ in range(9):
                    if speed == 4:
                        app.act("congestion")
                        app.act(" ")
                        app.act(" ")
                    advance(app, SECOND_NS // speed)
                self.assertEqual(app.city.tick, 9)
            finally:
                app.finish_trace("window_close")
            trace = app.trace
            assert trace is not None
            assert trace.path is not None and trace.turn_path is not None
            self.assertIsNone(trace.turn_error)
            self.assertEqual(UUID(trace.session_id.split("_", 1)[-1]).version, 7)
            self.assertEqual(UUID(trace.run_id.split("_", 1)[-1]).version, 7)
            turns = trace.turn_path.read_bytes()
            self.assertEqual(
                turns, b"".join(json_bytes(r) + b"\n" for r in records(trace.path))
            )
            start = json.loads(turns.splitlines()[0])
            self.assertTrue(start["segments"])
            self.assertTrue(all(s["created_tick"] == 0 for s in start["segments"]))
            self.assertTrue(
                all(t["created_tick"] == 1 for t in start["state"]["arrivals"])
            )
            results.append((turns, trace.path.read_bytes()))
        self.assertEqual(results[0][0], results[1][0])
        self.assertNotEqual(results[0][1], results[1][1])

    def test_unwritable_turn_directory_keeps_diagnostics(self):
        (self.path.parent / "turns").write_text("existing file")
        trace = RunTrace(42, True, self.path.parent)
        trace.emit("run_start", 0)
        trace.emit("tick_snapshot", 1, vehicles=[])
        trace.finish("complete", 1)
        assert trace.path is not None
        self.assertTrue(trace.turn_error)
        self.assertIsNone(trace.error)
        self.assertEqual(
            json.loads(trace.path.read_bytes().splitlines()[-1])["turn_error"],
            trace.turn_error,
        )
        self.assertEqual((self.path.parent / "turns").read_text(), "existing file")

    def test_lane_permissions_leave_junction_and_segment_ids_intact(self):
        result = []
        for closed in ([], ["to_i280"]):
            trace = RunTrace(42, True, self.path.parent)
            trace.emit(
                "run_start",
                0,
                scenario="regional",
                plan={"arms": ["i280", "bridge", "us101"], "closed": closed},
            )
            trace.emit("road_frame", 1, sample={"vehicles": []})
            trace.finish("complete", 1)
            assert trace.turn_path is not None
            result.append(json.loads(trace.turn_path.read_bytes())["setup"])
        self.assertEqual(result[0]["junction"], result[1]["junction"])
        self.assertEqual(result[0]["segments"], result[1]["segments"])
        self.assertEqual(len({row["id"] for row in result[0]["segments"]}), 3)
        self.assertNotEqual(result[0]["plan"], result[1]["plan"])

    def test_all_supported_events_and_stream_substeps(self):
        rows: list[dict[str, object]] = [{"event": "run_start", "scenario": "test"}]
        for event in ("replay_tick", "adoption_tick", "policy_tick", "feed_tick"):
            for feed in ("city", "crowd"):
                rows.append(
                    {
                        "event": event,
                        "feed": feed,
                        "percent": 30,
                        "reference": {"steps": [], "completed": 1},
                        "candidate": None,
                        "one_ns": 999,
                    }
                )
        rows.extend(
            [
                {
                    "event": "tick_snapshot",
                    "vehicles": [],
                    "built": ["surface"],
                    "route": "surface",
                    "ramp": False,
                },
                {
                    "event": "junction_frame",
                    "early": {"vehicles": []},
                    "late": {"vehicles": []},
                },
                {"event": "lane_frame", "sample": {"vehicles": []}},
                {
                    "event": "driving_frame",
                    "driving": {"step": 13},
                    "left": {"vehicles": []},
                    "right": {"vehicles": []},
                },
                {"event": "lane_frame", "sample": {"vehicles": []}},
            ]
        )
        self.write(rows)
        result = list(records(self.path))
        self.assertEqual(len(result), 13)
        self.assertEqual(
            [r["substep"] for r in result if r["event"] == "lane_frame"], [0, 1]
        )
        self.assertTrue(all(r["substep"] == 0 for r in result[:8]))
        self.assertNotIn("one_ns", str(result))

    def test_driving_manifest_restores_vehicle_identity(self):
        self.write(
            [
                {
                    "event": "run_start",
                    "demand": [{"slot": 1, "id": "uuid", "kind": "car"}],
                },
                {
                    "event": "driving_frame",
                    "driving": {"step": 13},
                    "left": {"vehicles": [{"slot": 1}]},
                    "right": {"vehicles": [{"slot": 1}]},
                },
            ]
        )
        state = next(records(self.path))["state"]
        self.assertEqual(state["left"]["vehicles"][0]["id"], "uuid")

    def test_reject_malformed_and_mixed_runs(self):
        for row in (
            {"event": "road_frame", "tick": True, "sample": {}},
            {"event": "road_frame"},
        ):
            self.write([row])
            with self.assertRaises(ValueError):
                list(records(self.path))
        self.write(
            [
                {"event": "run_start"},
                {"event": "road_frame", "sample": {}},
                {
                    "event": "road_frame",
                    "sample": {},
                    "run_id": "00000000-0000-4000-8000-000000000003",
                },
            ]
        )
        with self.assertRaisesRegex(ValueError, "mixed trace"):
            list(records(self.path))
        self.path.write_text('{"event":"a","event":"b"}\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(records(self.path))


if __name__ == "__main__":
    unittest.main()
