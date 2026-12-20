"""Fail-closed comparative measurement checks without compiling native crates."""

import sys
import unittest

from state_study import BACKENDS, TIMINGS, invoke, prove, study, validate


def result(backend="vec", case=(4, 8, 2)) -> dict:
    return dict(
        backend=backend,
        active=case[0],
        cold=case[1],
        ticks=case[2],
        digest="canonical-state",
        bytes=900,
        exits=2,
        changes=3,
        passed=True,
        **dict.fromkeys(TIMINGS, 10),
    )


class StateStudyTests(unittest.TestCase):
    def test_residency_excludes_snapshot_and_counts_every_record(self):
        def run(cmd):
            self.assertEqual(cmd[1], "--resident")
            return (
                {
                    "active": 4,
                    "cold": 8,
                    "ticks": 2,
                    "people": 6,
                    "buildings": 2,
                    "backend": cmd[2],
                    "ledger": 77,
                    "build_us": 3,
                    "sweep_us": 5,
                    "churn_us": 7,
                    "passed": True,
                },
                None,
                9,
            )

        summary = study("native", [(4, 8, 2)], 4, run, resident=True)
        self.assertEqual(summary["mode"], "resident")
        self.assertNotIn("snapshot_us", summary["summaries"][0]["metrics"])
        row = summary["trials"][0]["native"]
        row["people"] = 5
        with self.assertRaises(ValueError):
            validate(row, "vec", (4, 8, 2), resident=True)

    def test_no_timings_before_replay_gate(self):
        with self.assertRaises(ValueError):
            prove("native", lambda _: ({"passed": True}, None, 1))

    def test_rotating_fresh_invocations_and_ranges(self):
        calls = []

        def runner(command):
            calls.append(command)
            native = result(command[2])
            native["traffic_us"] = len(calls)
            return native, 1024, 100

        report = study("native", [(4, 8, 2)], 4, runner)
        self.assertEqual(len(calls), 16)
        self.assertEqual([c[1] for c in calls].count("--bulk-first"), 8)
        for backend in BACKENDS:
            self.assertEqual(
                sorted(
                    r["position"]
                    for r in report["trials"]
                    if r["native"]["backend"] == backend
                ),
                [1, 2, 3, 4],
            )
        self.assertEqual(
            report["summaries"][0]["metrics"]["traffic_us"],
            {"median": 9.5, "min": 1, "max": 14},
        )

    def test_semantic_or_partial_results_fail(self):
        for key in ("digest", "bytes", "exits", "changes"):

            def runner(command, key=key):
                native = result(command[2])
                if command[2] == "hecs":
                    native[key] = "different" if key == "digest" else 99
                return native, 1024, 100

            with self.subTest(key=key), self.assertRaises(ValueError):
                study("native", [(4, 8, 2)], 1, runner)
        for key in (*TIMINGS, "digest", "passed", "active"):
            native = result()
            del native[key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                validate(native, "vec", (4, 8, 2))

    def test_invalid_measurements_and_case(self):
        for value in (-1, True, 1.5):
            native = result()
            native["traffic_us"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(native, "vec", (4, 8, 2))
        with self.assertRaises(ValueError):
            study("native", [(4, 8, 2)], 0)

    @unittest.skipUnless(sys.platform == "win32", "Windows process memory contract")
    def test_peak_working_set_retained_after_exit(self):
        command = [
            sys.executable,
            "-I",
            "-c",
            'import json; x=bytearray(32*1024*1024); print(json.dumps({"ok":True}))',
        ]
        native, peak, elapsed = invoke(command)
        self.assertTrue(native["ok"])
        self.assertGreater(peak, 32 * 1024 * 1024)
        self.assertGreater(elapsed, 0)

    def test_child_failure_fails_closed(self):
        with self.assertRaises(RuntimeError):
            invoke([sys.executable, "-I", "-c", "raise SystemExit(2)"])


if __name__ == "__main__":
    unittest.main()
