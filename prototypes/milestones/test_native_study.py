"""Audit exact results, isolated fault copies, and retained genuine differences."""

import json
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import native_study
from choice_flow import MODES, PythonLookup
from scaling_study import save_mismatch


class WrongLookup(PythonLookup):
    def __init__(self):
        self.changed = False

    def find(self, body, cars, lane):
        result = super().find(body, cars, lane)
        if result is not None and not self.changed:
            self.changed = True
            return None
        return result


class WrongLibrary:
    def lookup(self):
        return WrongLookup()


@unittest.skipUnless(shutil.which("rustc"), "Optional Rust compiler unavailable")
class NativeStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = native_study.Study()

    def test_real_ordered_queries_and_raw_turns(self):
        study = self.study
        self.assertTrue(study.result["passed"])
        self.assertGreater(study.result["queries"], 100000)
        self.assertEqual(study.result["queries"], study.result["matched_queries"])
        self.assertEqual(study.result["steps"], study.reference.end + 1)
        self.assertEqual(study.result["steps"], study.result["matched_steps"])
        for mode in MODES:
            self.assertEqual(study.queries[mode], study.native_queries[mode])
            self.assertTrue(study.queries[mode])
        self.assertEqual(list(study.turns()), list(study.candidate.turns()))
        self.assertEqual(list(study.turns()), list(study.python.turns()))
        json.dumps(study.result, allow_nan=False)

    def test_fault_copy_isolated_and_first_field_exact(self):
        study = self.study
        before = list(study.turns())
        with patch.object(native_study, "save_mismatch") as save:
            result = study.inject()
            save.assert_not_called()
        self.assertEqual(result["step"], 190)
        self.assertEqual(result["field"], "state.sample.solo.vehicles[0].x")
        self.assertTrue(result["detected"])
        self.assertEqual(result["actual"], result["expected"] + 1.0)
        self.assertEqual(before, list(study.turns()))
        self.assertTrue(study.result["passed"])
        json.dumps(result, allow_nan=False)

    def test_positions_only_for_actual_solo_focus_queries(self):
        for mode, queries in self.study.queries.items():
            for query in queries:
                self.assertEqual(
                    bool(query.positions), mode == "solo" and query.slot == 0
                )
        probe = next(q for q in self.study.queries["solo"] if q.positions)
        self.assertIsInstance(probe.positions, tuple)
        self.assertIn(probe.slot, [p[0] for p in probe.positions])

    def test_positions_only_difference_retains_exact_distinct_bytes(self):
        original = native_study.RecordingLookup

        class PerturbedRecording(original):
            def find(self, body, cars, lane):
                leader = super().find(body, cars, lane)
                if (
                    not isinstance(self.lookup, PythonLookup)
                    and self.capture
                    and self.step == 190
                    and body.trip["slot"] == 0
                ):
                    query = self.queries[-1]
                    positions = list(query.positions)
                    slot, x, lanes, kind, length = positions[0]
                    positions[0] = (slot, x + 1e-12, lanes, kind, length)
                    self.queries[-1] = replace(query, positions=tuple(positions))
                return leader

        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(native_study, "RecordingLookup", PerturbedRecording),
                patch.object(
                    native_study,
                    "save_mismatch",
                    side_effect=lambda a, b, step: save_mismatch(
                        a, b, step, root=directory
                    ),
                ) as save,
            ):
                study = native_study.Study(library=self.study.library)
            self.assertEqual(study.result["matched_steps"], 672)
            first = study.result["first_difference"]
            self.assertEqual(first["step"], 190)
            self.assertEqual(first["field"], "query.positions[0].x")
            self.assertNotEqual(first["expected"], first["actual"])
            self.assertEqual(save.call_count, 1)
            folder = Path(first["evidence"])
            self.assertNotEqual(
                (folder / "reference.jsonl").read_bytes(),
                (folder / "candidate.jsonl").read_bytes(),
            )

    def test_earliest_query_across_modes_precedes_committed_difference(self):
        # A tiny study isolates ordering: required mode differs later than all;
        # committed bytes differ later still. Only the earliest pair is saved.
        class FixtureStudy:
            def __init__(self, seed, *, lookup_factory=None):
                self.native = False
                if lookup_factory is not None:
                    for mode in MODES:
                        recorder = lookup_factory(mode)
                        self.native = not isinstance(recorder.lookup, PythonLookup)
                        step = 4 if mode == "all" else 8
                        recorder.queries.append(
                            native_study.Query(step, 0, 1, 1 if self.native else 2)
                        )

            def turns(self):
                for step in range(11):
                    yield native_study.json_bytes(
                        {"step": step, "value": int(self.native and step == 10)}
                    )

        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(native_study.choice_study, "Study", FixtureStudy),
                patch.object(
                    native_study,
                    "save_mismatch",
                    side_effect=lambda a, b, step: save_mismatch(
                        a, b, step, root=directory
                    ),
                ) as save,
            ):
                study = native_study.Study(library=self.study.library)
            self.assertEqual(study.result["first_difference"]["step"], 4)
            self.assertEqual(study.result["first_difference"]["mode"], "all")
            self.assertEqual(save.call_count, 1)

    def test_genuine_difference_retains_first_pair_once(self):
        with tempfile.TemporaryDirectory() as directory:

            def retain(a, b, step):
                return save_mismatch(a, b, step, root=directory)

            with patch.object(
                native_study, "save_mismatch", side_effect=retain
            ) as save:
                study = native_study.Study(library=WrongLibrary())
            self.assertFalse(study.result["passed"])
            self.assertLess(study.result["matched_queries"], study.result["queries"])
            self.assertEqual(save.call_count, 1)
            first = study.result["first_difference"]
            evidence = Path(first["evidence"])
            self.assertNotEqual(
                (evidence / "reference.jsonl").read_bytes(),
                (evidence / "candidate.jsonl").read_bytes(),
            )
            self.assertIn(first["mode"], MODES)
            self.assertIsInstance(first["step"], int)


class ExactDifferenceTests(unittest.TestCase):
    def test_missing_record_and_null_list_item(self):
        found = native_study.difference(b'{"x": 1}\n', b"", 7, "rust")
        self.assertEqual(found["step"], 7)
        self.assertEqual(found["actual"], None)
        self.assertIsNotNone(native_study.first_field([], [None]))

    def test_subprecision_value_and_query_fields(self):
        self.assertEqual(
            (
                native_study.first_field({"x": 1.0}, {"x": 1.0000000000000002})
                or (None,)
            )[0],
            "x",
        )
        self.assertEqual(
            (native_study.first_field({"leader": 2}, {"leader": None}) or (None,))[0],
            "leader",
        )
        self.assertIsNone(native_study.first_field([1, 2], [1, 2]))


if __name__ == "__main__":
    unittest.main()
