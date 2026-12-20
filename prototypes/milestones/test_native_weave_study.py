"""End-to-end replay for the two accepted Rust lane-policy comparisons."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from intake_study import WINDOW, build
from native_weave_playback import Playback
from native_weave_study import CASES, Study, native, reference
from native_weave_telemetry import safe_fields
from sim_identity import json_bytes
from turn_export import records


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = build()

    def test_legacy_turn_bytes_and_driver_identity_for_two_seeds(self):
        for case, count in (("pass", 455), ("weave", 396)):
            ids = []
            for seed in (42, 7):
                actual = native(self.exe, case, seed)
                self.assertEqual(len(actual), count)
                for step, (expected, turn) in enumerate(
                    zip(reference(case, seed), actual, strict=True)
                ):
                    self.assertEqual(turn, expected, (case, seed, step))
                setup = json.loads(actual[0])["setup"]
                demand = (
                    setup["demand"]
                    if case == "pass"
                    else setup["inputs"]["requests"]["open"]
                )
                ids.append(demand[0]["id"])
            self.assertNotEqual(ids[0], ids[1])

    def test_rear_clear_and_pass_accounting(self):
        study = Study(executable=self.exe)
        self.assertEqual(
            study.holds,
            {
                "merge": 266,
                "reserve": 306,
                "release": 353,
                "brake": 367,
                "overtake": 381,
                "final": 454,
            },
        )
        for i in range(306, 353):
            s = study.payload(i)
            self.assertEqual((s["left_held"], s["right_held"]), (4, 6))
        self.assertEqual(study.payload(353)["right_held"], 2)
        self.assertEqual(study.final["effects"]["net_saved"], 59)
        self.assertEqual(study.final["effects"]["focus_saved"], 29)
        self.assertEqual([study.trips[k]["travel"] for k in study.arms], [375, 346])
        self.assertEqual(
            [study.last_counts[k]["brake_events"] for k in study.arms], [5, 8]
        )

    def test_one_step_arrival_change_and_missed_exit(self):
        study = Study(executable=self.exe)
        study.select("weave")
        self.assertEqual(
            study.holds,
            {"merge": 95, "gap": 226, "cutoff": 248, "fork": 345, "final": 395},
        )
        inputs = study.setup()["inputs"]["requests"]
        for early, late in zip(inputs["open"], inputs["closed"], strict=True):
            self.assertEqual(early["id"], late["id"])
            self.assertEqual(
                late["arrival"] - early["arrival"], int(early["slot"] == 2)
            )
        s = study.payload(226)
        self.assertTrue(s["rejected"])
        self.assertLess(s["gap"], s["needed"])
        self.assertEqual((s["left_held"], s["right_held"]), (6, 2))
        self.assertEqual(study.payload(248)["right_outcome"], "committed")
        self.assertEqual(study.trips["closed"]["route_result"], "missed_exit")
        self.assertEqual(study.trips["open"]["route_result"], "exit")
        self.assertEqual([study.trips[k]["travel"] for k in study.arms], [365, 366])
        self.assertEqual(study.final["closed"]["counts"]["completed"], 3)

    def test_recorded_turns_survive_case_switch_and_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            study = Study(executable=self.exe, directory=folder)
            p = Playback(study, folder)
            session = p.trace.session_id
            expected_paths = []
            try:
                for case in CASES:
                    if case != study.case:
                        p.select(case)
                    self.assertEqual(p.trace.session_id, session)
                    for i in range(study.end + 1):
                        data = study.payload(i)
                        self.assertEqual(data, safe_fields(data))
                    p.speed = 4
                    for phase, step in study.holds.items():
                        p.play()
                        while p.running:
                            p.advance()
                        self.assertEqual(
                            (p.step, p.payload()["native_weave"]["phase"]),
                            (step, phase),
                        )
                    assert p.trace.turn_path is not None
                    expected_paths.append((p.trace.turn_path, p.trace.path, case))
                    self.assertTrue(study.verify(p.trace.turn_path)["passed"])
                    fault = study.fault()
                    self.assertFalse(fault["passed"])
                    self.assertEqual(
                        fault["first"]["tick"], 306 if case == "pass" else 226
                    )
                    self.assertIn("lanes", fault["first"]["field"])
                    self.assertTrue(Path(fault["first"]["evidence"]).exists())
            finally:
                p.close()
            for turns, trace, case in expected_paths:
                expected = b"".join(reference(case, 42))
                self.assertEqual(turns.read_bytes(), expected)
                self.assertEqual(
                    b"".join(json_bytes(r) + b"\n" for r in records(trace)), expected
                )
            short = Path(folder) / "short.jsonl"
            short.write_bytes(
                b"".join(
                    expected_paths[1][0].read_bytes().splitlines(keepends=True)[:-1]
                )
            )
            self.assertFalse(study.verify(short)["passed"])

    def test_reject_unknown_input(self):
        for opts in (
            ["--passing", "--seed", "no"],
            ["--weave", "extra"],
            ["--passing", "--seed"],
            ["--weave", "--seed", "3", "--seed", "4"],
        ):
            proc = subprocess.run(
                [self.exe, *opts],
                capture_output=True,
                creationflags=WINDOW,
                timeout=60,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, b"")


if __name__ == "__main__":
    unittest.main()
