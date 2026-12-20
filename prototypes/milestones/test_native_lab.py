"""Native lab reporting uses matched runs and real inspection requests."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import choice_study
from choice_flow import MODES, PythonLookup
from native_demo import probes, vehicle
from native_lab import benchmark, fingerprint, profile, simulate
from native_study import RecordingLookup


class LabTests(unittest.TestCase):
    def test_profile_tracks_actual_calls_and_probe_cases(self):
        queries = {m: [] for m in MODES}
        study = choice_study.Study(
            42,
            lookup_factory=lambda mode: RecordingLookup(
                PythonLookup(), queries[mode], mode == "solo"
            ),
        )
        report = profile(42)
        self.assertEqual(report["lookup_calls"], sum(map(len, queries.values())))
        self.assertGreater(report["lookup_self_s"], 0)
        self.assertEqual(fingerprint(study), fingerprint(simulate(42)))
        records = queries["solo"]
        truck, both, clear = (records[index] for index in probes(records))
        self.assertEqual((truck.leader, truck.lane), (1, 2))
        self.assertEqual(vehicle(truck, 1)[3], "truck")
        self.assertEqual(set(vehicle(both, 0)[2]), {1, 2})
        self.assertEqual(both.step, 190)
        self.assertIsNone(clear.leader)
        self.assertIn(clear.lane, vehicle(clear, 0)[2])

    def test_warmup_then_alternating_matched_timings(self):
        trial = SimpleNamespace(requests=[0], frames=[{"step": 0}], outcomes={})
        ref = SimpleNamespace(trials=dict.fromkeys(MODES, trial))
        lib = SimpleNamespace(toolchain="fixture")
        study = SimpleNamespace(
            result={"passed": True}, reference=ref, seed=42, library=lib
        )
        with (
            patch("native_lab.simulate", return_value=ref) as replay,
            patch("native_lab.gc.collect"),
            patch(
                "native_lab.perf_counter_ns",
                side_effect=[0, 1000, 2000, 5000, 5000, 10000, 10000, 13000],
            ),
        ):
            result = benchmark(study, 2)
        self.assertEqual(
            [c.args[1] for c in replay.call_args_list],
            [None, lib, None, lib, lib, None],
        )
        self.assertEqual(
            result["samples_ns"], {"python": [1000, 3000], "rust": [3000, 5000]}
        )
        self.assertEqual((result["python_us"], result["rust_us"]), (2, 4))
        other = SimpleNamespace(requests=[0], frames=[{"step": 1}], outcomes={})
        with (
            patch(
                "native_lab.simulate",
                return_value=SimpleNamespace(trials=dict.fromkeys(MODES, other)),
            ),
            self.assertRaisesRegex(ValueError, "Different"),
        ):
            benchmark(study, 2)

    def test_never_time_mismatched_or_unbalanced_runs(self):
        study = SimpleNamespace(result={"passed": False})
        for pairs in (0, -2, 1, 3, True, 2):
            with self.assertRaises(ValueError):
                benchmark(study, pairs)
