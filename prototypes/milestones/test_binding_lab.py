"""Fault reporting and matched synthetic fork costs; real Node when installed."""

import shutil
import unittest
from dataclasses import asdict
from unittest.mock import patch

import binding_lab
from binding_wire import WireError
from detour import Observation, stock


def python_exchange(request):
    reply = {key: value for key, value in request.items() if key != "items"}
    reply["items"] = [
        {"id": item["id"], **asdict(stock(Observation(**item["observation"])))}
        for item in reversed(request["items"])
    ]
    return reply


class BindingLabTests(unittest.TestCase):
    def test_fault_matrix_validates_order_and_errors(self):
        requests = []

        def capture(request):
            requests.append((request["run"], request["batch"]))
            return python_exchange(request)

        with (
            patch.object(binding_lab, "node_exchange", side_effect=capture),
            patch.object(binding_lab, "sleep") as delay,
        ):
            results = binding_lab.faults(42)
        self.assertEqual(len(results), 8)
        self.assertTrue(all(row["passed"] for row in results), results)
        delay.assert_called_once_with(0.01)
        self.assertEqual(len(requests), 9)
        self.assertEqual(requests[5][1], 1)
        self.assertEqual(requests[6][1], 1)
        self.assertNotEqual(requests[5][0], requests[6][0])

    def test_runtime_failure_is_never_a_passing_fault(self):
        for code in ("runtime", "timeout"):
            with (
                self.subTest(code=code),
                patch.object(
                    binding_lab, "node_exchange", side_effect=WireError(code, "test")
                ),
            ):
                results = binding_lab.faults(42)
                self.assertTrue(all(row["actual"] == code for row in results))
                self.assertFalse(any(row["passed"] for row in results))

    def test_benchmark_checks_decisions_and_reports_medians(self):
        with patch.object(binding_lab, "node_exchange", side_effect=python_exchange):
            results = binding_lab.benchmark(42, sizes=(1, 64), repeats=3)
        self.assertEqual([row["size"] for row in results], [1, 64])
        for row in results:
            self.assertTrue(row["matched"])
            self.assertEqual(row["repeats"], 3)
            self.assertGreaterEqual(row["python_ms"], 0)
            self.assertGreaterEqual(row["node_ms"], 0)
            self.assertEqual(row["us_each"], row["node_ms"] * 1000 / row["size"])

    def test_benchmark_rejects_mismatch_and_transport_failure(self):
        def wrong(request):
            reply = python_exchange(request)
            reply["items"][0]["reason"] = "valid but different"
            return reply

        with (
            patch.object(binding_lab, "node_exchange", side_effect=wrong),
            self.assertRaisesRegex(ValueError, "differ"),
        ):
            binding_lab.benchmark(42, sizes=(1,), repeats=1)
        with (
            patch.object(
                binding_lab, "node_exchange", side_effect=WireError("runtime", "test")
            ),
            self.assertRaises(WireError),
        ):
            binding_lab.benchmark(42, sizes=(1,), repeats=1)

    def test_benchmark_rejects_invalid_dimensions(self):
        for sizes, repeats in (((0,), 1), ((4097,), 1), ((True,), 1), ((1,), 0)):
            with (
                self.subTest(sizes=sizes, repeats=repeats),
                self.assertRaises(ValueError),
            ):
                binding_lab.benchmark(42, sizes=sizes, repeats=repeats)

    def test_benchmark_takes_independent_medians(self):
        with (
            patch.object(binding_lab, "node_exchange", side_effect=python_exchange),
            patch.object(
                binding_lab,
                "perf_counter",
                side_effect=(0, 1, 2, 6, 10, 13, 14, 16, 20, 22, 24, 30),
            ),
        ):
            result = binding_lab.benchmark(42, sizes=(1,), repeats=3)[0]
        self.assertEqual(result["python_ms"], 2000)
        self.assertEqual(result["node_ms"], 4000)

    def test_synthetic_forks_are_stable_varied_and_distinct(self):
        observations = binding_lab._observations(42, 4096)
        self.assertEqual(observations, binding_lab._observations(42, 4096))
        self.assertEqual(len({item.vehicle_id for item in observations}), 4096)
        self.assertEqual(
            {stock(item).route for item in observations}, {"surface", "freeway"}
        )
        self.assertEqual(
            {item.report_tick for item in observations}, {None, 29, 30, 31}
        )

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_real_node_fault_matrix(self):
        results = binding_lab.faults(42)
        self.assertTrue(all(row["passed"] for row in results), results)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_real_node_benchmark(self):
        results = binding_lab.benchmark(42, sizes=(1, 64), repeats=1)
        self.assertTrue(all(row["matched"] for row in results))


if __name__ == "__main__":
    unittest.main()
