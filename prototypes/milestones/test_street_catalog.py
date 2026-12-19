"""Street definitions retain identity and distinguish land from displacement."""

import copy
import tempfile
import unittest
from pathlib import Path

from sim_identity import json_bytes
from street_catalog import KEYS, PARCELS, Part, Street, impact, load


class StreetCatalogTests(unittest.TestCase):
    def test_stock_dimensions_and_continuing_identity(self):
        streets = [load(key) for key in KEYS]
        self.assertEqual([s.width for s in streets], [10, 10, 24, 18])
        for key in ("ab", "ba"):
            self.assertEqual(
                len({p.id for s in streets for p in s.lanes if p.key == key}), 1
            )
        self.assertEqual(len({p.id for p in PARCELS}), 14)
        self.assertEqual(len({p.building_id for p in PARCELS}), 14)

    def test_roundtrip_and_external_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "street.json"
            for key in KEYS:
                original = load(key)
                path.write_bytes(json_bytes(original.snapshot()))
                loaded = load("custom", path)
                self.assertEqual(loaded.parts, original.parts)
                self.assertEqual(loaded.key, "custom")

    def test_geometric_accounting(self):
        self.assertEqual(impact(load("base")).affected, ())
        wide, custom = impact(load("wide")), impact(load("custom"))
        self.assertEqual((wide.extra_area, custom.extra_area), (1000, 400))
        self.assertEqual((len(wide.removed), len(custom.removed)), (8, 4))
        self.assertGreater(len(wide.affected), len(wide.removed))
        self.assertEqual(len(wide.affected), 12)
        # Exactly touching lot frontage at ±7m has no positive-area take.
        boundary = Street("custom", "boundary", (Part("a", "median", 14, None, None),))
        self.assertEqual(impact(boundary).affected, ())
        # Exactly touching the nearest buildings at ±8m does not remove them.
        boundary = Street("custom", "boundary", (Part("a", "median", 16, None, None),))
        self.assertEqual(impact(boundary).removed, ())

    def test_malformed_public_definitions(self):
        baseline = load("base").snapshot()
        cases = []
        for field, value in (("version", True), ("name", ""), ("parts", [])):
            case = copy.deepcopy(baseline)
            case[field] = value
            cases.append(case)
        for field, value in (
            ("width", float("nan")),
            ("width", True),
            ("width", -1),
            ("direction", "west"),
            ("access", "secret"),
            ("kind", "code"),
        ):
            case = copy.deepcopy(baseline)
            case["parts"][2][field] = value
            cases.append(case)
        duplicate = copy.deepcopy(baseline)
        duplicate["parts"].append(duplicate["parts"][1])
        cases.append(duplicate)
        for width in (10**500, float("inf")):
            case = copy.deepcopy(baseline)
            case["parts"][1]["width"] = width
            cases.append(case)
        oversized = copy.deepcopy(baseline)
        for part in oversized["parts"]:
            part["width"] = 10
        cases.append(oversized)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            import json

            for case in cases:
                with self.subTest(case=case):
                    path.write_text(json.dumps(case), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load("custom", path)

    def test_duplicate_json_fields_and_floating_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            text = json_bytes(load("base").snapshot()).decode()
            path.write_text(
                text.replace('"version":1', '"version":1,"version":1'), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                load("custom", path)
        boundary = Street(
            "custom", "rounding", (Part("a", "median", 16.000000000000004, None, None),)
        )
        self.assertEqual(impact(boundary).removed, ())


if __name__ == "__main__":
    unittest.main()
