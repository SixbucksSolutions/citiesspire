"""Queue fixtures reproduce the independent original headless acceptance path."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fixture_queue import change, make, run, validate
from sim_identity import json_bytes
from test_bridge import HeadlessBridge, run_to
from turn_export import records


class QueueFixtureTests(unittest.TestCase):
    def original(self, seed):
        with TemporaryDirectory() as directory:
            window = HeadlessBridge.__new__(HeadlessBridge)
            window.seed = seed
            window.trace_dir = Path(directory)
            window.trace_enabled = True
            HeadlessBridge.__init__(window)
            window.act("surface")
            window.act("ramp")
            window.act(" ")
            run_to(window, 40)
            window.act("freeway")
            window.act(" ")
            run_to(window, 60)
            assert window.trace is not None
            return [json_bytes(row) + b"\n" for row in records(window.trace.path)]

    def test_repeat_matches_original_acceptance_without_window_or_trace(self):
        for seed in (42, 7):
            body = make("queue", seed)
            original = self.original(seed)
            with (
                patch("bridge.tk.Tk", side_effect=AssertionError("no Tk")),
                patch("bridge.RunTrace", side_effect=AssertionError("no trace")),
            ):
                first = list(run("queue", seed, body))
                second = list(run("queue", seed, body))
            self.assertEqual(first, original)
            self.assertEqual(second, first)
            self.assertEqual(len(first), 60)

    def test_simulation_only_imports_in_fresh_process(self):
        script = """
import builtins
original_import = builtins.__import__
def guarded(name, *args, **kwargs):
    if name.split('.')[0] in {'tkinter', 'bridge'}:
        raise AssertionError('GUI dependency imported')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded
from fixture_queue import make, run
assert len(list(run('queue', 42, make('queue', 42)))) == 60
"""
        result = subprocess.run(
            [sys.executable, "-B", "-c", script],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_delayed_build_changes_actual_traffic_then_restores(self):
        body = make("queue", 42)
        altered = copy.deepcopy(body)
        change("queue", altered)
        original = [json.loads(line) for line in run("queue", 42, body)]
        changed = [json.loads(line) for line in run("queue", 42, altered)]
        self.assertEqual(original[:40], changed[:40])
        self.assertNotEqual(
            original[40]["state"]["built"], changed[40]["state"]["built"]
        )
        self.assertTrue(
            any(
                a["state"]["vehicles"] != b["state"]["vehicles"]
                for a, b in zip(original[40:], changed[40:], strict=True)
            )
        )
        self.assertEqual(make("queue", 42), body)
        self.assertEqual(
            original, [json.loads(line) for line in run("queue", 42, body)]
        )

    def test_strict_input_validation(self):
        body = make("queue", 42)
        validate("queue", 42, body)
        for value in (True, 0, 60, "40", None):
            altered = copy.deepcopy(body)
            altered["inputs"]["commands"][2]["after_tick"] = value
            with self.assertRaises(ValueError):
                validate("queue", 42, altered)
        altered = copy.deepcopy(body)
        altered["inputs"]["requests"][0]["kind"] = "truck"
        if altered == body:
            altered["inputs"]["requests"][0]["kind"] = "car"
        with self.assertRaises(ValueError):
            validate("queue", 42, altered)
        altered = copy.deepcopy(body)
        altered["unexpected"] = 1
        with self.assertRaises(ValueError):
            validate("queue", 42, altered)
        with self.assertRaises(ValueError):
            make("unknown", 42)
        with self.assertRaises(ValueError):
            make("queue", True)

    def test_input_only_integer_manifest_is_bounded_and_complete(self):
        body = make("queue", 42)
        self.assertLess(len(json_bytes(body)), 256 * 1024)

        def check(value):
            self.assertIsNot(type(value), float)
            if isinstance(value, dict):
                for child in value.values():
                    check(child)
            elif isinstance(value, list):
                for child in value:
                    check(child)

        check(body)
        issued = {row["id"] for row in body["inputs"]["requests"]}
        arrived = {
            row["id"]
            for line in run("queue", 42, body)
            for row in json.loads(line)["state"]["arrivals"]
        }
        self.assertEqual(issued, arrived)


if __name__ == "__main__":
    unittest.main()
