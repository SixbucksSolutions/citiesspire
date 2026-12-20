"""The input corpus is separate from both replay output and its pinned digests."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from fixture_format import CASES, FIXTURES, LIMIT, MAX_INTEGER, parse, read
from fixture_lab import Suite, changed, compare, generate, load, manifest, run
from sim_identity import json_bytes


class ContractTests(unittest.TestCase):
    def test_bounded_unique_integer_only_json(self):
        for raw in (
            b'{"x":1,"x":1}',
            b'{"x":{"y":0,"y":1}}',
            b'{"x":1.0}',
            b'{"x":1e0}',
            b'{"x":-0}',
            b'{"x":NaN}',
            b'{"x":Infinity}',
            b'{"x":-9007199254740992}',
            b'{"x":9007199254740992}',
            b'{"x":"\\ud800"}',
            b'{"x":"\xff"}',
            b"[]",
            b"{}",
            b" " * (LIMIT + 1),
        ):
            with self.subTest(raw=raw[:20]), self.assertRaises(ValueError):
                parse(raw)
        self.assertEqual(parse(json_bytes({"x": MAX_INTEGER})), {"x": MAX_INTEGER})

    def test_inputs_are_current_and_have_no_results_or_host_fields(self):
        def fields(item):
            if isinstance(item, dict):
                yield from item
                item = list(item.values())
            if isinstance(item, list):
                for element in item:
                    yield from fields(element)

        for name in CASES:
            with self.subTest(case=name):
                document = load(FIXTURES / (name + ".json"), name)
                self.assertEqual(json_bytes(document), json_bytes(generate(name)))
                self.assertTrue(
                    {"creation", "paths", "units", "order", "inputs"}
                    <= set(document["body"])
                )
                self.assertFalse(
                    set(fields(document))
                    & {
                        "session_id",
                        "run_id",
                        "timestamp_utc",
                        "worker_id",
                        "elapsed_ns",
                        "sha256",
                        "expected",
                        "outcomes",
                        "frames",
                        "result",
                    }
                )

    def test_fail_closed_on_unversioned_and_incompatible_documents(self):
        original = load(FIXTURES / "diversion.json")
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "probe.json"
            for key, value in (
                ("schema", "future"),
                ("case", "unknown"),
                ("seed", True),
                ("seed", 43),
                ("body", []),
                ("expected", {}),
            ):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    file.write_bytes(json_bytes({**original, key: value}))
                    load(file)
            with self.assertRaises(ValueError):
                load(FIXTURES / "merge.json", "lane_choice")
            for unsupported in (True, 27, None):
                altered = deepcopy(original)
                altered["body"]["inputs"]["commands"][3]["after_tick"] = unsupported
                file.write_bytes(json_bytes(altered))
                with self.assertRaises(ValueError):
                    load(file)

    def test_stream_comparison_is_exact_even_on_length_or_signed_zero(self):
        a = b'{"tick":1,"state":{"x":0.0}}\n'
        b = b'{"tick":1,"state":{"x":-0.0}}\n'
        self.assertEqual(compare([a], [a, b])["first"]["record"], 2)
        self.assertEqual(compare([a, b], [a])["first"]["after"], "absent")
        self.assertTrue(compare([a], [b])["first"]["field"].startswith("byte["))


class FixtureLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite = Suite()
        cls.result = cls.suite.replay()

    def test_all_accepted_streams_and_real_interventions(self):
        proof = self.result
        self.assertTrue(proof["passed"])
        self.assertEqual(
            (proof["cases"], proof["runs"], proof["matched"], proof["total"]),
            (4, 8, 1731, 1731),
        )
        for name, first, state in (
            ("queue", 41, 41),
            ("merge", 1, 227),
            ("lane_choice", 1, 167),
            ("diversion", 29, 30),
        ):
            original = json_bytes(self.suite.docs[name])
            change = self.suite.intervene(name)
            self.assertTrue(change["changed"])
            self.assertEqual(change["first"]["record"], first)
            self.assertEqual(change["state_change"]["record"], state)
            self.assertEqual(json_bytes(self.suite.docs[name]), original)

    def test_export_is_independent_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder) / "proof"
            self.suite.export(bundle)
            with self.assertRaises(FileExistsError):
                self.suite.export(bundle)
            index = read(bundle / "reference" / "index.json")
            self.assertEqual(set(index), set(CASES))
            for name in CASES:
                path = bundle / "inputs" / (name + ".json")
                ref = bundle / "reference" / (name + ".jsonl")
                self.assertEqual(ref.read_bytes(), b"".join(self.suite.streams[name]))
                self.assertEqual(index[name], manifest(self.suite.streams[name]))
                self.assertEqual(load(path), self.suite.docs[name])
            # Run from a different working directory with the reference file absent.
            case = bundle / "inputs" / "diversion.json"
            (bundle / "reference" / "diversion.jsonl").unlink()
            command = [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("fixture_lab.py").resolve()),
                "--run",
                str(case),
            ]
            output = subprocess.check_output(command, cwd=folder)
            self.assertEqual(output, b"".join(self.suite.streams["diversion"]))
            case.write_bytes(json_bytes(changed(load(case))))
            later = list(run(load(case)))
            self.assertNotEqual(later, list(self.suite.streams["diversion"]))
            self.assertEqual(json.loads(later[29])["choice"]["route"], "freeway")

    def test_repeatable_but_unapproved_output_fails(self):
        from unittest.mock import patch

        from fixture_lab import REFERENCE

        corrupted = read(REFERENCE)
        corrupted["queue"]["sha256"] = "0" * 64
        with (
            tempfile.TemporaryDirectory() as folder,
            patch(
                "fixture_lab.read",
                side_effect=lambda path: corrupted if path == REFERENCE else read(path),
            ),
        ):
            suite = Suite()
            result = suite.replay()
            self.assertEqual(result["matched"], 1731)
            self.assertFalse(result["passed"])
            with self.assertRaises(ValueError):
                suite.export(Path(folder) / "not-approved")
