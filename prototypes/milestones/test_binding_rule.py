"""Exercise Node directly, independently of the Python wire adapter."""

import copy
import itertools
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from detour import Observation, stock
from example_policy import SurfaceLimit

HERE = Path(__file__).resolve().parent
NODE = shutil.which("node")
EXAMPLES = json.loads((HERE / "binding_examples.json").read_text(encoding="utf-8"))


@unittest.skipUnless(NODE, "Node is not installed")
class BindingRuleTests(unittest.TestCase):
    def invoke(self, request):
        assert NODE is not None
        return subprocess.run(
            [NODE, str(HERE / "binding_rule.mjs")],
            input=request.encode("utf-8") if isinstance(request, str) else request,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def exchange(self, request):
        result = self.invoke(json.dumps(request))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout)

    def test_published_examples(self):
        for case in EXAMPLES:
            with self.subTest(case=case["name"]):
                self.assertEqual(self.exchange(case["request"]), case["reply"])

    def test_v2_examples_preserve_v1_embedded_uuids(self):
        legacy = json.loads(
            (HERE / "binding_examples_v1.json").read_text(encoding="utf-8")
        )
        for old, current in zip(legacy, EXAMPLES, strict=True):
            migrated = copy.deepcopy(old)
            for direction in ("request", "reply"):
                envelope = migrated[direction]
                self.assertEqual(envelope["schema"], "citiesspire.detour.v1")
                envelope["schema"] = "citiesspire.detour.v2"
                envelope["run"] = "run_" + envelope["run"]
                for item in envelope["items"]:
                    item["id"] = "decision_" + item["id"]
                    for name in ("observation", "event"):
                        if name in item:
                            item[name]["vehicle_id"] = (
                                "vehicle_" + item[name]["vehicle_id"]
                            )
            self.assertEqual(migrated, current)
            result = self.invoke(json.dumps(old["request"]))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b"")

    def test_v2_rejects_bare_wrong_type_and_wrong_version_ids(self):
        for case in (EXAMPLES[0], EXAMPLES[2]):
            baseline = case["request"]
            event_key = "observation" if baseline["operation"] == "decide" else "event"
            for field, kind, uuid in (
                ("run", "run", "019b0000-0000-7000-8000-000000000001"),
                ("id", "decision", "097217b3-99fc-482a-9cee-5ab92b12f5bf"),
                ("vehicle_id", "vehicle", "19ac3f1d-591a-4755-9bed-2ad6489c3a9e"),
            ):
                wrong_version = (
                    "019b0000-0000-7000-8000-000000000001"
                    if kind != "run"
                    else "19ac3f1d-591a-4755-9bed-2ad6489c3a9e"
                )
                for value in (
                    uuid,
                    "other_" + uuid,
                    kind + "_" + uuid.upper(),
                    kind + "_" + wrong_version,
                ):
                    with self.subTest(
                        operation=baseline["operation"], field=field, value=value
                    ):
                        request = copy.deepcopy(baseline)
                        if field == "run":
                            request[field] = value
                        elif field == "id":
                            request["items"][0][field] = value
                        else:
                            request["items"][0][event_key][field] = value
                        result = self.invoke(json.dumps(request))
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, b"")

    def test_policy_boundary_matrix_and_reversed_delivery(self):
        for model, reference in (("stock.v1", stock), ("limit0.v1", SurfaceLimit(0))):
            request = copy.deepcopy(EXAMPLES[0]["request"])
            request["model"] = model
            expected = []
            request["items"] = []
            for number, (known, report, count) in enumerate(
                itertools.product(
                    (False, True), (None, 0, 29, 30, 31), (0, 1, 2147483647)
                )
            ):
                item = copy.deepcopy(EXAMPLES[0]["request"]["items"][0])
                item["id"] = f"decision_00000000-0000-4000-8000-{number:012x}"
                item["observation"].update(
                    known_blocked=known, report_tick=report, surface_count=count
                )
                decision = reference(Observation(**item["observation"]))
                expected.append(
                    {
                        "id": item["id"],
                        "route": decision.route,
                        "reason": decision.reason,
                    }
                )
                request["items"].append(item)
            self.assertEqual(self.exchange(request)["items"], list(reversed(expected)))

    def test_observer_only_echoes_seen_route(self):
        for route in ("surface", "freeway"):
            request = copy.deepcopy(EXAMPLES[2]["request"])
            request["items"][0]["event"]["route"] = route
            self.assertEqual(
                self.exchange(request)["items"],
                [{"id": request["items"][0]["id"], "seen": route}],
            )

    def test_invalid_requests_emit_no_reply(self):
        baseline = EXAMPLES[0]["request"]
        malformed = ["{}", "[]", "null", "{} {}", '{"x":1,"x":2}', b"\xff"]
        for field, value in (
            ("schema", "future"),
            ("batch", True),
            ("batch", 0),
            ("operation", "unknown"),
            ("run", "019B0000-0000-7000-8000-000000000001"),
            ("model", "unknown"),
            ("items", [{}] * 4097),
        ):
            request = copy.deepcopy(baseline)
            request[field] = value
            malformed.append(json.dumps(request))
        for field, value in (
            ("tick", True),
            ("tick", 0),
            ("tick", 1.5),
            ("slot", -1),
            ("surface_count", 2147483648),
            ("known_blocked", 1),
            ("city_feed", {}),
            ("vehicle_id", "bad"),
            ("extra", 1),
        ):
            request = copy.deepcopy(baseline)
            request["items"][0]["observation"][field] = value
            malformed.append(json.dumps(request))
        duplicate = copy.deepcopy(baseline)
        duplicate["items"] *= 2
        malformed.append(json.dumps(duplicate))
        # Even an otherwise valid envelope must reject duplicate JSON keys.
        malformed.append(
            json.dumps(baseline).replace('"batch": 1', '"batch": 1, "batch": 1')
        )
        malformed.append(json.dumps(baseline).replace('"batch": 1', '"batch": 1.0'))
        malformed.append(json.dumps(baseline).replace('"batch": 1', '"batch": 1e0'))
        malformed.append(b" " * 4194305)
        for reason in ("", " ", "\u00e9", "\n", "x" * 161):
            request = copy.deepcopy(EXAMPLES[2]["request"])
            request["items"][0]["event"]["reason"] = reason
            malformed.append(json.dumps(request))
        # A comma-bearing key must not impersonate two distinct field names.
        request = copy.deepcopy(baseline)
        del request["batch"]
        del request["items"]
        request["batch,items"] = []
        malformed.append(json.dumps(request))
        for request in malformed:
            with self.subTest(request=str(request)[:80]):
                result = self.invoke(request)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")

    def test_empty_and_maximum_batch(self):
        request = copy.deepcopy(EXAMPLES[0]["request"])
        request["items"] = []
        self.assertEqual(self.exchange(request)["items"], [])
        for number in range(4096):
            item = copy.deepcopy(EXAMPLES[0]["request"]["items"][0])
            item["id"] = f"decision_00000000-0000-4000-8000-{number:012x}"
            request["items"].append(item)
        self.assertEqual(len(self.exchange(request)["items"]), 4096)
