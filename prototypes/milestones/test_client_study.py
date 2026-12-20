"""Five reference cases, ordered commands and actual client recording parity."""

import json
import shutil
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from choice_flow import PythonLookup
from client_flow import CASES, STAGES, Run, commands, decode, execute, identities
from client_playback import Playback
from client_study import Study, check_records, parity
from fixture_format import LIMIT
from sim_identity import json_bytes
from turn_export import records


class CommandsTests(unittest.TestCase):
    def test_exact_schema_and_order(self):
        stream = commands()
        self.assertEqual(decode(stream), json.loads(stream))
        self.assertEqual([c["case"] for c in decode(stream)["commands"]], list(CASES))
        for bad in (
            b'{"seed":0,"seed":1}',
            b"{}",
            b" " * (LIMIT + 1),
            stream.replace(b"42", b"true"),
            stream.replace(b'"merge"', b'"pass"'),
            stream.replace(b"32", b"28", 1),
            stream.replace(b"32", b"29"),
            stream.replace(b"true", b"1"),
        ):
            with self.assertRaises(ValueError):
                decode(bad)
        for seed in (True, json.loads("1.1"), 2**53):
            with self.assertRaises(ValueError):
                commands(seed)

    def test_preserves_accepted_frames_and_events(self):
        run = Run(commands())
        self.assertEqual(
            run.holds,
            {
                "merge": 158,
                "pass": 784,
                "detour": 1123,
                "isolated": 1808,
                "bridge": 2471,
                "final": 3023,
            },
        )
        cursor = 0
        for cmd in decode(commands())["commands"]:
            case = cmd["case"]
            original = execute(cmd, 42, PythonLookup)
            for step, raw in enumerate(original.turns()):
                accepted = json.loads(raw)
                actual = json.loads(run.records[cursor])
                self.assertEqual(actual["tick"], cursor)
                self.assertEqual(actual["substep"], accepted["substep"])
                sample = actual["state"]["sample"]
                self.assertEqual((sample["case"], sample["local_step"]), (case, step))
                self.assertEqual(sample["frame"], accepted["state"]["sample"])
                if cursor:
                    self.assertNotIn("setup", actual)
                cursor += 1
        self.assertEqual(cursor, 3024)
        self.assertEqual(cursor, run.end + 1)
        self.assertEqual(len(run.queries), 32516)
        self.assertEqual(run.times_ns["total"], sum(run.times_ns[k] for k in STAGES))

    def test_report_change_takes_effect_only_in_diversion_cases(self):
        a, b = Run(commands()), Run(commands(warning=28))
        self.assertEqual(a.ids, b.ids)
        delta = {s["case"] for s, t in zip(a.samples, b.samples, strict=True) if s != t}
        self.assertEqual(delta, {"detour", "isolated"})
        self.assertFalse(a.sample(910 + 156)["frame"]["informed"])
        self.assertTrue(b.sample(910 + 156)["frame"]["informed"])
        self.assertEqual(b.sample(910 + 156)["frame"]["route"], "surface")
        self.assertNotEqual(a.records[0], b.records[0])
        self.assertNotEqual(Run(commands(43)).ids, a.ids)

    def test_identity_integrity_and_first_query_difference(self):
        a, b = Run(commands()), Run(commands())
        self.assertEqual(a.ids, b.ids)
        manifests = deepcopy(b.setup["variants"])
        manifests["merge"]["demand"][0]["id"] = manifests["merge"]["demand"][1]["id"]
        with self.assertRaises(ValueError):
            identities(manifests, b.samples)
        b.samples[0]["frame"]["vehicles"][0]["id"] = b.ids["merge"][0]
        with self.assertRaises(ValueError):
            identities(b.setup["variants"], b.samples)
        q = b.queries[0]
        b.queries[0] = replace(q, leader=999)
        with TemporaryDirectory() as directory:
            check = parity(a, b, directory)
            self.assertFalse(check["passed"])
            self.assertEqual(check["matched"], 3024)
            self.assertEqual(check["first"]["stage"], "query")
            self.assertEqual(check["first"]["tick"], q.step)
            path = Path(check["first"]["evidence"])
            self.assertTrue((path / "candidate.jsonl").exists())

    def test_malformed_short_and_extra_record(self):
        run = Run(commands())
        with TemporaryDirectory() as directory:
            for where, lines in (
                (1, [b"invalid\n", *run.records[1:]]),
                (3024, run.records[:-1]),
                (3025, [*run.records, run.records[-1]]),
            ):
                result = check_records(run, lines, directory)
                self.assertFalse(result["passed"])
                self.assertEqual(result["first"]["record"], where)
                if where > 3024:
                    self.assertNotIn("tick", result["first"])
                else:
                    self.assertEqual(result["first"]["tick"], where - 1)


@unittest.skipUnless(shutil.which("rustc"), "requires Rust")
class ClientTests(unittest.TestCase):
    def test_window_bytes_clocks_navigation_and_replay(self):
        with TemporaryDirectory() as root:
            study = Study(directory=root, repeats=1)
            self.assertTrue(study.result["passed"])
            self.assertEqual(study.result["ids"], 31)
            self.assertEqual(study.result["matched_queries"], 32516)
            self.assertEqual(study.view.ids, study.reference.ids)
            self.assertEqual(study.view.records, study.reference.records)
            for cost in study.costs.values():
                self.assertEqual(set(cost), {*STAGES, "total"})
                self.assertGreater(cost["total"], 0)
            p = Playback(study, root)
            path = p.trace.turn_path
            assert path is not None
            expected = b"".join(study.reference.turns())
            self.assertEqual(path.read_bytes(), expected)
            self.assertNotIn(b'"camera"', expected)
            self.assertNotIn(b'"times_ns"', expected)
            self.assertNotIn(b'"elapsed_ns"', expected)
            p.play()
            p.advance()
            p.play()
            self.assertFalse(p.running)
            p.speed = 4
            for name, step in study.holds.items():
                p.play()
                while p.running:
                    p.advance()
                self.assertEqual(p.step, step)
                self.assertEqual(p.payload()["client"]["phase"], name)
                original = p.current
                for camera in ("follow", "overview"):
                    p.move_camera(camera)
                    self.assertEqual(p.step, step)
                    self.assertEqual(p.current, original)
                    scene = study.scene(step)
                    self.assertEqual(
                        scene["focus_id"],
                        study.view.ids[scene["case"]][scene["focus_slot"]],
                    )
                    self.assertEqual(scene["unserved"], int(name == "isolated"))
                if name == "pass":
                    self.assertEqual(scene["vehicles"][0]["lanes"], [2, 1])
            fault = study.inject()
            p.verified(fault)
            self.assertTrue(fault["detected"])
            first = fault["first"]
            self.assertEqual(
                (first["tick"], first["case"], first["step"]), (784, "pass", 329)
            )
            self.assertEqual(
                first["field"], "state.sample.frame.candidate.vehicles[0].lanes[0]"
            )
            self.assertEqual((first["before"], first["after"]), (2, 3))
            self.assertEqual(path.read_bytes(), expected)
            restored = study.verify(path)
            self.assertTrue(restored["passed"])
            p.verified(restored)
            p.close()
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(
                b"".join(json_bytes(r) + b"\n" for r in records(p.trace.path)), expected
            )
            copy = Path(root) / "swapped.jsonl"
            copy.write_bytes(expected.replace(b'"slot":101', b'"slot":102', 1))
            self.assertFalse(study.verify(copy)["passed"])
