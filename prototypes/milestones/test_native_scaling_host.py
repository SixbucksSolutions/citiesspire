"""Check the host inventory and isolated native scaling process boundary."""

import json
import os
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import native_scaling_host as metrics


def command(source):
    return [sys.executable, "-B", "-c", source]


class HostTests(unittest.TestCase):
    def test_windows_counts_group_relative_cores_without_retaining_ids(self):
        def record(group, thread, core, level):
            return struct.pack(
                "<IIIHBBBBB13x", 32, 0, 391, group, thread, core, 0, 0, level
            )

        data = (
            record(0, 0, 0, 1)
            + struct.pack("<II", 8, 7)  # skip an unknown record kind
            + record(0, 1, 0, 1)
            + record(1, 0, 0, 1)
            + record(1, 1, 1, 0)
        )
        self.assertEqual(
            metrics._classes(data),
            [
                {"class": 0, "physical_cores": 1, "logical_processors": 1},
                {"class": 1, "physical_cores": 2, "logical_processors": 3},
            ],
        )
        for invalid in b"", data[:-1], data + b"x", bytes(8), struct.pack("<II", 8, 0):
            self.assertIsNone(metrics._classes(invalid))

    def test_worker_limit_and_optional_system_inventory(self):
        cases = [(12, 3, 3), (4, 8, 4), (128, None, 64), (None, None, 1)]
        for available, affinity, limit in cases:
            info = {"available_processors": available, "physical_cores": None}
            with (
                patch.object(metrics, "hardware", return_value=info),
                patch.object(metrics, "_affinity", return_value=affinity),
                patch.object(metrics, "_windows_classes", side_effect=OSError),
            ):
                report = metrics.host()
            self.assertEqual(report["worker_limit"], limit)
            self.assertIsNone(report["efficiency_classes"])
            self.assertIn("unobserved", report["placement"])
            self.assertEqual(json.loads(json.dumps(report)), report)

    def test_fresh_child_process_and_positive_time(self):
        result, peak, elapsed = metrics.invoke(
            command("import os, json; print(json.dumps({'pid': os.getpid()}))")
        )
        self.assertNotEqual(result["pid"], os.getpid())
        self.assertGreater(elapsed, 0)
        if sys.platform in ("win32", "linux"):
            self.assertGreater(peak or 0, 0)
        else:
            self.assertIsNone(peak)

    def test_unavailable_windows_peak_preserves_result(self):
        with patch.object(metrics, "windows_peak", side_effect=OSError):
            self.assertIsNone(metrics._windows_peak(SimpleNamespace(_handle=1)))

    def test_linux_waits_for_exact_child_and_converts_kib(self):
        process = SimpleNamespace(pid=741)
        usage = SimpleNamespace(ru_maxrss=123)
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(os, "WNOHANG", 1, create=True),
            patch.object(
                os, "wait4", return_value=(741, 0, usage), create=True
            ) as wait,
        ):
            self.assertEqual(metrics._wait(process), 123 * 1024)
            wait.assert_called_once_with(741, 1)
            self.assertEqual(process.returncode, 0)

    def test_failed_incomplete_and_oversized_output(self):
        with self.assertRaisesRegex(RuntimeError, "exited 7"):
            metrics.invoke(command("print({}); raise SystemExit(7)"))
        for output in ("", "[]", "{", "{}{}", '{"v":NaN}'):
            with self.assertRaises((TypeError, ValueError)):
                metrics.invoke(command(f"print({output!r})"))
        with (
            patch.object(metrics, "MAX_RESULT", 1),
            self.assertRaisesRegex(ValueError, "Oversized"),
        ):
            metrics.invoke(command("print({})"))

    def test_timeout(self):
        with (
            patch.object(metrics, "TIMEOUT_SECONDS", 0.01),
            self.assertRaisesRegex(RuntimeError, "timed out"),
        ):
            metrics.invoke(command("import time; time.sleep(5)"))
