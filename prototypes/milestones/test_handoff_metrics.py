"""Check measurement boundaries without starting the traffic study or GUI."""

import subprocess
import unittest
from unittest.mock import patch

import handoff_metrics as metrics


class HandoffMetricsTests(unittest.TestCase):
    def test_digest_concatenates_utf8_without_separators(self):
        self.assertEqual(
            metrics._digest([b"a", b"bc"]),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )
        self.assertEqual(
            metrics._digest([b"\xc3\xa9"]), metrics._digest(iter([b"\xc3\xa9"]))
        )

    def test_invalid_worker_or_seed_never_spawns(self):
        with patch.object(metrics.subprocess, "run") as launch:
            for workers in (0, 3, True):
                with self.assertRaises(ValueError):
                    metrics.measure(workers)
            with self.assertRaises(ValueError):
                metrics.measure(1, True)
            launch.assert_not_called()

    def test_fresh_bounded_child_each_time(self):
        output = subprocess.CompletedProcess(
            [],
            0,
            '{"elapsed_us":1,"peak_bytes":2,"digest":"' + "a" * 64 + '","completed":3}',
            "",
        )
        with patch.object(metrics.subprocess, "run", return_value=output) as launch:
            self.assertEqual(metrics.measure(1)["completed"], 3)
            metrics.measure(2, 99)
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(launch.call_args.args[0][-2:], ["2", "99"])
            self.assertEqual(launch.call_args.kwargs["timeout"], 180)
            self.assertTrue(launch.call_args.kwargs["check"])

    def test_invalid_child_data_is_rejected(self):
        valid = {"elapsed_us": 0, "peak_bytes": 1, "digest": "a" * 64, "completed": 0}
        self.assertEqual(metrics._validate(valid), valid)
        for key, value in (
            ("elapsed_us", True),
            ("peak_bytes", 0),
            ("completed", -1),
            ("digest", "A" * 64),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                metrics._validate(dict(valid, **{key: value}))
        with self.assertRaises(ValueError):
            metrics._validate({})

    def test_process_peak_is_positive(self):
        self.assertGreater(metrics._peak_bytes(), 0)


if __name__ == "__main__":
    unittest.main()
