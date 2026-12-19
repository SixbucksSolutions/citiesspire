"""Run real traffic across process, worker and checkpoint boundaries."""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import incident
from replay import Replay
from replay_inputs import suite
from restore_check import compare_lines, verify
from sim_identity import creation, entity_id, json_bytes, parse_id
from traffic import RUN_LENGTH
from traffic_checkpoint import checkpoint, commit, restore
from turn import TurnGraph, vehicle_id


def reverse(work, items):
    return list(reversed(work(items)))


def legacy_checkpoint(data):
    """Independent test conversion, checked against frozen pre-migration hashes."""

    def bare(value):
        if (
            isinstance(value, str)
            and len(value) == 44
            and value.startswith(("vehicle_", "segment_"))
        ):
            return value.split("_", 1)[1]
        if isinstance(value, list):
            return [bare(item) for item in value]
        if isinstance(value, dict):
            return {bare(key): bare(item) for key, item in value.items()}
        return value

    state = bare(json.loads(data))
    assert isinstance(state, dict)
    state["schema"] = "citiesspire.traffic-checkpoint.v1"
    return json_bytes(state)


class SimulationIdentityTests(unittest.TestCase):
    def test_keys_ignore_scheduling_and_separate_entity_families(self):
        kinds = ("citizen", "building", "segment", "vehicle", "junction")

        def build(sequence):
            return {
                kind: creation(
                    42, kind, ("district-5", 10, 3), created_tick=10, created_substep=2
                )
                for kind in sequence
            }

        one = build(kinds)
        self.assertEqual(json_bytes(one), json_bytes(build(reversed(kinds))))
        ids = {v["id"] for v in one.values()}
        self.assertEqual(len(ids), len(kinds))
        for kind, row in one.items():
            self.assertEqual(row["created_tick"], 10)
            self.assertEqual(row["created_substep"], 2)
            self.assertTrue(row["id"].startswith(kind + "_"))
            self.assertEqual(parse_id(row["id"], kind).version, 4)
            self.assertNotIn(entity_id(43, kind, ("district-5", 10, 3)), ids)
            self.assertNotIn(
                entity_id(42, kind, ("district-5", 10, 3), world="other"), ids
            )
            self.assertNotIn(entity_id(42, kind, ("district-5", 10, 4)), ids)
        self.assertEqual(entity_id(42, "vehicle", 5), vehicle_id(42, 5))
        self.assertEqual(
            vehicle_id(42, 5), "vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088"
        )
        for key in (None, True, object(), {}, [], (2, 1.1)):
            with self.assertRaises(ValueError):
                entity_id(42, "citizen", key)

    def test_json_has_strict_numbers_and_stable_order(self):
        self.assertEqual(json_bytes({"z": 0, "a": "市"}), '{"a":"市","z":0}'.encode())
        with self.assertRaises(ValueError):
            json_bytes({"x": float("nan")})

    def test_entity_birth_matches_actual_arrivals(self):
        engine = Replay(suite()[1], incident.inline)
        first = json.loads(commit(engine))
        self.assertTrue(first["segments"])
        self.assertTrue(all(seg["created_tick"] == 0 for seg in first["segments"]))
        self.assertEqual(
            len(first["segments"]), len({seg["id"] for seg in first["segments"]})
        )
        row = json.loads(commit(engine))
        self.assertEqual([d["id"] for d in row["created"]], row["events"]["arrivals"])
        self.assertTrue(all(d["created_tick"] == row["tick"] for d in row["created"]))
        self.assertEqual([step["substep"] for step in row["steps"]], list(range(1, 13)))


class CheckpointTests(unittest.TestCase):
    def test_unsupported_models_and_changed_rule_contents_are_rejected(self):
        engine = Replay(suite()[1], incident.inline)
        raw = json.loads(checkpoint(engine))
        rules = raw["milestones"]["rules"]
        rules[next(iter(rules))] = "exports >= 999999"
        with self.assertRaisesRegex(ValueError, "milestone"):
            restore(json_bytes(raw), incident.inline)
        graph = engine.city.graph
        models = dict(graph.models)
        models["incident_demand"] = replace(
            models["incident_demand"], run=lambda *args, **kwargs: ()
        )
        engine.city.graph = TurnGraph(graph.definition(), models)
        with self.assertRaisesRegex(ValueError, "built-in"):
            checkpoint(engine)

    def test_next_turn_and_saved_state_match_at_every_boundary(self):
        for case in suite():
            original = Replay(case, incident.inline)
            for tick in range(RUN_LENGTH):
                with self.subTest(case=case.name, tick=tick):
                    saved = checkpoint(original)
                    with patch.object(
                        Replay, "advance", side_effect=AssertionError("prefix replayed")
                    ):
                        resumed = restore(saved, reverse)
                    self.assertEqual(checkpoint(resumed), saved)
                    self.assertEqual(commit(original), commit(resumed))
                    self.assertEqual(checkpoint(original), checkpoint(resumed))

    def test_legacy_migration_matches_v2_at_every_boundary(self):
        for case in suite():
            original = Replay(case, incident.inline)
            for tick in range(RUN_LENGTH + 1):
                with self.subTest(case=case.name, tick=tick):
                    current = checkpoint(original)
                    old = legacy_checkpoint(current)
                    with patch.object(
                        Replay, "advance", side_effect=AssertionError("prefix replayed")
                    ):
                        resumed = restore(old, reverse)
                    self.assertEqual(checkpoint(resumed), current)
                    if tick < RUN_LENGTH:
                        self.assertEqual(commit(original), commit(resumed))

    def test_legacy_bytes_match_pre_migration_checkpoints(self):
        # Captured from the committed v1 writer and identity implementation.
        expected = {
            (1, 14): "5ff630a824b2fac2a2748a3493aa4f274dd0a92398559a191d80a7d6f9d0fc66",
            (2, 29): "5c01a31d65963d4bd859734b2bdb951ea059197e76b90acc9761ce8300f4acab",
            (2, 30): "7778fb83430dc46fd18bdc70c28df32aa2c5ea9d8ad32124f825a111c4a2c83d",
            (2, 40): "a0621d63948ced8fa8895e78437ff30dfa18726ea7b15d1650bc2d34edf94aac",
            (3, 30): "3a0461d336b65e78bc2a7f39b4fddb8f3738f10f0bae8669ba0ad65674c5c599",
        }
        for index, case in enumerate(suite()):
            engine = Replay(case, incident.inline)
            for tick in range(1, 41):
                commit(engine)
                if (index, tick) in expected:
                    current = checkpoint(engine)
                    legacy = legacy_checkpoint(current)
                    self.assertEqual(
                        hashlib.sha256(legacy).hexdigest(), expected[index, tick]
                    )
                    resumed = restore(legacy, reverse)
                    self.assertEqual(checkpoint(resumed), current)

    def test_identity_reference_fields_are_strict_in_both_versions(self):
        engine = Replay(suite()[2], incident.inline)
        for _ in range(30):
            commit(engine)
        current = checkpoint(engine)
        for data in (current, legacy_checkpoint(current)):
            for field in (
                ("segments", 0, "id"),
                ("waiting", 0, "id"),
                ("freeway", "bodies", 0, "id"),
                ("freeway", "held", 0),
                ("freeway", "grant"),
                ("fork", "surface", 0, "id"),
                ("fork", "observation", "vehicle_id"),
                ("metrics", "demand", 1, 1, 0),
                ("metrics", "finished", 0),
            ):
                for invalid in (
                    "wrong",
                    "vehicle_11111111-1111-4111-8111-111111111111",
                    "building_6b009084-d5cd-4b46-b9bf-b32b50c4c088",
                    "6B009084-D5CD-4B46-B9BF-B32B50C4C088",
                    "6b009084d5cd4b46b9bfb32b50c4c088",
                    "6b009084-d5cd-5b46-b9bf-b32b50c4c088",
                    7,
                    None,
                ):
                    if invalid is None and field == ("freeway", "grant"):
                        continue
                    with self.subTest(schema=json.loads(data)["schema"], field=field):
                        state = json.loads(data)
                        target = state
                        for key in field[:-1]:
                            target = target[key]
                        target[field[-1]] = invalid
                        with self.assertRaises(ValueError):
                            restore(json_bytes(state), incident.inline)
            state = json.loads(data)
            roads = next(iter(state["metrics"]["visits"].values()))
            state["metrics"]["visits"] = {"wrong": roads}
            with self.assertRaises(ValueError):
                restore(json_bytes(state), incident.inline)
            state = json.loads(data)
            state["unknown"] = "unsupported"
            with self.assertRaises(ValueError):
                restore(json_bytes(state), incident.inline)
            for invalid in (b" " + data, data[:-1] + b',"tick":30}'):
                with self.assertRaises(ValueError):
                    restore(invalid, incident.inline)

    def test_export_and_fresh_process_resume(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "proof"
            report = verify(suite(43)[2], 30, 4, folder)
            self.assertEqual(report["matched_ticks"], 60)
            self.assertTrue(report["matching_suffix"])
            direct = (folder / "uninterrupted.jsonl").read_bytes()
            self.assertEqual(direct, (folder / "restored.jsonl").read_bytes())
            for field in (
                "session_id",
                "run_id",
                "timestamp_utc",
                "elapsed_ns",
                "workers",
                "duration_ns",
            ):
                self.assertNotIn(f'"{field}"'.encode(), direct)
            suffix = subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).with_name("restore_check.py")),
                    "--resume",
                    str(folder / "checkpoint.json"),
                    "--workers",
                    "2",
                ],
                env={**os.environ, "PYTHONHASHSEED": "431"},
            )
            self.assertEqual(suffix, b"".join(direct.splitlines(keepends=True)[30:]))
            self.assertEqual(json.loads(suffix.splitlines()[0])["tick"], 31)
            with self.assertRaises(FileExistsError):
                verify(suite()[0], 30, 2, folder)

    def test_bad_saves_do_not_become_runtime_state(self):
        engine = Replay(suite()[2], incident.inline)
        for _ in range(30):
            commit(engine)
        data = checkpoint(engine)
        for edit in (
            lambda s: s.update(schema="other"),
            lambda s: s.update(tick=31),
            lambda s: s["waiting"][0].update(id="wrong"),
            lambda s: s["freeway"].update(turn=9),
            lambda s: s["segments"].clear(),
            lambda s: s["graph"].clear(),
            lambda s: s["fork"].update(route="not-a-road"),
            lambda s: s["metrics"].update(finished=[]),
            lambda s: s.update(extra="unsupported"),
        ):
            state = json.loads(data)
            edit(state)
            with self.assertRaises(ValueError):
                restore(json_bytes(state), incident.inline)
        for bad in (data[:-3], b"{}", b"null", b"x" * 2_100_000):
            with self.assertRaises(ValueError):
                restore(bad, incident.inline)

    def test_exact_comparison_reports_first_changed_byte(self):
        left = [b'{"v":1}\n'] * RUN_LENGTH
        right = left.copy()
        right[6] = b'{"v":1.0}\n'
        self.assertEqual(json.loads(left[6]), json.loads(right[6]))
        matched, diff = compare_lines(left, right)
        self.assertEqual(matched, 59)
        self.assertEqual(diff, {"tick": 7, "byte": 6, "field": "encoding"})


if __name__ == "__main__":
    unittest.main()
