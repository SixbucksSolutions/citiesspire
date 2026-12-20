"""Cross-language checks for traffic-case FILE --diversion."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from fixture_format import FIXTURES, read
from intake_study import WINDOW, build
from native_route_playback import Playback
from native_route_study import SOURCE, Study, native, reference
from native_route_telemetry import safe_fields
from sim_identity import json_bytes
from turn_export import records


class NativeRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = build()

    def test_both_clocks_all_modes_match_including_every_event(self):
        for mode, count in (("original", 573), ("detour", 573), ("isolated", 563)):
            for late in (False, True):
                actual = native(self.exe, mode, late)
                self.assertEqual(len(actual), count)
                for step, (ref, run) in enumerate(
                    zip(reference(mode, late), actual, strict=True)
                ):
                    self.assertEqual(ref, run, (mode, late, step))
                    data = json.loads(run)["state"]["sample"]
                    c = data["counts"]
                    self.assertEqual(
                        c["requested"], c["completed"] + c["unserved"] + c["unfinished"]
                    )
                    self.assertEqual(
                        c["unfinished"], c["offmap"] + len(data["vehicles"])
                    )
                    if step < 520:
                        self.assertTrue(all(v["x"] <= 560 for v in data["vehicles"]))
                        self.assertEqual(c["completed"], 0)

    def test_effective_time_history_and_admission(self):
        study = Study(executable=self.exe)
        self.assertEqual(
            study.timing,
            {
                "first_report": 29,
                "early": {"informed": 29, "decision": 156},
                "late": {"informed": 33, "decision": 168},
            },
        )
        for late, step in ((False, 156), (True, 168)):
            study.select("detour", late)
            self.assertEqual(study.holds["decision"], step)
            self.assertEqual(study.holds["branch"], 213)
            self.assertEqual(study.payload(120)["informed"], not late)
            self.assertEqual(study.payload(155)["closed"], 0)
            self.assertEqual(study.payload(156)["closed"], 1)
            self.assertEqual(study.rows[step - 1]["route"], "freeway")
            self.assertEqual(
                study.plans[step], ["us101", "junction", "surface", "receiver"]
            )
            self.assertEqual(study.sample(step)["history"], ["us101", "junction"])
            self.assertEqual(study.sample(step)["vehicles"][1]["lanes"], [1, 2])
            self.assertEqual(study.rows[519]["counts"]["queued"], 2)
            self.assertEqual(
                [t["history"][2] for t in study.final["outcomes"]],
                ["freeway", "surface"],
            )
            self.assertEqual(
                [t["resolved_step"] for t in study.final["outcomes"]], [562, 572]
            )
            study.select("isolated", late)
            failure = study.rows[step]["events"][-1]
            self.assertEqual(failure["event"], "no_route")
            self.assertEqual(failure["at"], study.rows[step - 1]["vehicles"][1])
            self.assertIsNone(study.plans[step])
            self.assertEqual(study.rows[519]["counts"]["queued"], 1)
            driver = study.final["outcomes"][1]
            self.assertEqual(driver["id"], study.focus_id)
            self.assertEqual(driver["status"], "unserved")
            self.assertIsNone(driver["travel"])
            self.assertEqual(driver["history"], ["us101", "junction"])
        self.assertEqual(study.cases["original", False], study.cases["original", True])

    def test_immutable_window_fresh_replay_and_first_difference(self):
        with tempfile.TemporaryDirectory() as folder:
            study = Study(directory=folder, executable=self.exe)
            p = Playback(study, folder)
            previous = []
            try:
                for mode, late in study.cases:
                    p.select(mode, late)
                    for step in range(study.end + 1):
                        row = study.payload(step)
                        self.assertEqual(safe_fields(row), row)
                    p.speed = 4
                    for phase, at in study.holds.items():
                        p.play()
                        while p.running:
                            p.advance()
                        self.assertEqual(
                            (p.step, p.payload()["native_route"]["phase"]), (at, phase)
                        )
                    assert p.trace.turn_path is not None
                    saved = p.trace.turn_path
                    self.assertTrue(study.verify(saved)["passed"])
                    previous.append((saved, p.trace.path, mode, late))
                    fault = study.fault()
                    self.assertFalse(fault["passed"])
                    first = fault["first"]
                    self.assertEqual(
                        first["tick"],
                        211 if mode == "original" else (168 if late else 156),
                    )
                    self.assertEqual(first["field"], "state.sample.route")
                    self.assertTrue(Path(first["evidence"]).exists())
            finally:
                p.close()
            for saved, trace, mode, late in previous:
                expected = b"".join(reference(mode, late))
                self.assertEqual(saved.read_bytes(), expected)
                self.assertEqual(
                    b"".join(json_bytes(t) + b"\n" for t in records(trace)), expected
                )
            self.assertFalse(study.verify(previous[0][0])["passed"])

    def test_validation_fails_before_emitting_a_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "modified.json"
            for field in ("time", "id", "mode", "case"):
                source = read(SOURCE)
                if field == "time":
                    source["body"]["inputs"]["commands"][3]["after_tick"] = 30
                elif field == "id":
                    trips = source["body"]["creation"]["requests"]
                    trips[1]["id"] = trips[0]["id"]
                elif field == "case":
                    source = read(FIXTURES / "merge.json")
                path.write_bytes(json_bytes(source))
                mode = "invalid" if field == "mode" else "detour"
                bad = subprocess.run(
                    [self.exe, path, "--diversion", mode],
                    capture_output=True,
                    check=False,
                    creationflags=WINDOW,
                    timeout=30,
                )
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(bad.stdout, b"")


if __name__ == "__main__":
    unittest.main()
