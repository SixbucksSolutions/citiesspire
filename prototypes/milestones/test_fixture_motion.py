"""Independent acceptance and intervention checks for portable motion inputs."""

import hashlib
import json
import unittest
from copy import deepcopy

from choice_study import Study as ChoiceStudy
from east_study import Study as EastStudy
from fixture_motion import change, make, run, validate
from sim_identity import entity_id, json_bytes


class MotionFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {
            case: list(run(case, 42, make(case, 42)))
            for case in ("merge", "lane_choice")
        }

    def test_original_acceptance_and_replay(self):
        for case, study, count, digest in (
            (
                "merge",
                EastStudy,
                939,
                "d57d1bd82c68c1da02ad2f4e20ea34bc4ae57b6f25aba791956eeabc9732b7af",
            ),
            (
                "lane_choice",
                ChoiceStudy,
                672,
                "4308cedb64f55d70795e79f67f7cdcb77b88cfe18fea4fdcb3372457ecc72161",
            ),
        ):
            with self.subTest(case=case):
                rows = self.records[case]
                self.assertEqual(len(rows), count)
                self.assertEqual(hashlib.sha256(b"".join(rows)).hexdigest(), digest)
                self.assertEqual(rows, list(study(42).turns()))
                self.assertEqual(rows, list(run(case, 42, make(case, 42))))

    def test_integer_only_and_creation_keys(self):
        def walk(value):
            self.assertIn(type(value), (dict, list, str, int, bool, type(None)))
            if isinstance(value, dict):
                for key, item in value.items():
                    self.assertIs(type(key), str)
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        for case in self.records:
            body = make(case, 42)
            walk(body)
            self.assertLess(len(json_bytes(body)), 256 * 1024)
            for record in body["creation"]["vehicles"]:
                self.assertEqual(
                    record["id"],
                    entity_id(
                        42, "vehicle", record["key"], world=body["creation"]["world"]
                    ),
                )
            validate(case, 42, json.loads(json_bytes(body)))

    def test_intervention_changes_committed_traffic_and_leaves_original(self):
        for case, original in self.records.items():
            body = make(case, 42)
            isolated = deepcopy(body)
            change(case, isolated)
            validate(case, 42, isolated)
            changed = list(run(case, 42, isolated))
            # Ignore setup demand/profile changes: authoritative traffic state must change.
            self.assertTrue(
                any(
                    json.loads(a)["state"] != json.loads(b)["state"]
                    for a, b in zip(original, changed, strict=False)
                )
            )
            self.assertEqual(body, make(case, 42))

    def test_fixed_manifest_and_constants_rejected(self):
        for case in self.records:
            for mutate in (
                lambda b: b["inputs"]["requests"].pop(),
                lambda b: b["inputs"]["requests"][1].update(lane=1),
                lambda b: b["inputs"]["motion"].update(car_length=15),
                lambda b: b["creation"].update(world="wrong"),
                lambda b: b.update(unknown=0),
            ):
                body = make(case, 42)
                mutate(body)
                with self.assertRaises(ValueError):
                    validate(case, 42, body)

    def test_invalid_editable_types_and_range(self):
        for case in self.records:
            for value in (True, 1.5, "2", -1, 10001):
                body = make(case, 42)
                if case == "merge":
                    body["inputs"]["requests"][2]["lane"] = value
                else:
                    body["inputs"]["requests"][0]["profile"]["threshold"] = value
                with self.assertRaises(ValueError):
                    validate(case, 42, body)


if __name__ == "__main__":
    unittest.main()
