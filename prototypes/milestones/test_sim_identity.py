"""Identity must not depend on which process sees a creation request first."""

import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4, uuid7

from sim_identity import entity_id, parse_id, typed_id, vehicle_id
from trace_ids import new_run_id, new_session_id


def _spawn(partition):
    """Independent interpreters with distinct hash seeds, orders and overlap."""
    code = """
import json,sys
from sim_identity import entity_id, vehicle_id
rows = []
for i in json.load(sys.stdin):
    rows.append([i,vehicle_id(42,i),entity_id(42,'citizen',('household',i//4,i%4)),
                 entity_id(42,'building',('parcel',i,1))])
print(json.dumps(rows))
"""
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-B", "-c", code],
            cwd=Path(__file__).parent,
            input=json.dumps(partition).encode(),
            env={**os.environ, "PYTHONHASHSEED": str(partition[0] + 1)},
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    )


class PrefixTests(unittest.TestCase):
    def test_independent_processes_agree_on_overlapping_assignments(self):
        slots = list(range(192))
        chunks = [slots, slots[::-1], slots[1::2], slots[2::3]]
        with ThreadPoolExecutor(max_workers=len(chunks)) as pool:
            futures = [pool.submit(_spawn, chunk) for chunk in chunks]
            parts = [f.result() for f in reversed(futures)]
        self.assertEqual(
            [len(rows) for rows in parts], list(map(len, reversed(chunks)))
        )
        expected = {i: values for i, *values in parts[-1]}
        self.assertEqual(len(expected), len(slots))
        for rows in parts:
            for i, *values in rows:
                self.assertEqual(expected[i], values)
        self.assertEqual(
            len({v for row in expected.values() for v in row}), 3 * len(slots)
        )
        self.assertEqual(
            expected[60][0], "vehicle_19ac3f1d-591a-4755-9bed-2ad6489c3a9e"
        )

    def test_domain_prefix_and_uuid_must_both_match(self):
        for kind, prefix in (
            ("citizen", "citizen"),
            ("vehicle", "vehicle"),
            ("road_segment", "road_segment"),
            ("road-segment", "road_segment"),
            ("site", "site"),
            ("request", "request"),
            ("fork", "decision"),
            ("building", "building"),
            ("junction", "junction"),
            ("road", "road"),
        ):
            with self.subTest(kind=kind):
                value = entity_id(42, kind, ("district", 5))
                ident = parse_id(value, kind)
                self.assertEqual(value, f"{prefix}_{ident}")
                self.assertEqual(ident.version, 4)
                self.assertEqual(parse_id(str(ident), kind, legacy=True), ident)
                for invalid in (
                    str(ident),
                    "other_" + str(ident),
                    value.upper(),
                    value + " ",
                    prefix + "_" + value,
                    prefix + "_" + str(uuid7()),
                ):
                    with self.assertRaises(ValueError):
                        parse_id(invalid, kind)

    def test_recording_ids_are_distinct_from_entity_ids(self):
        session, run = new_session_id(), new_run_id()
        self.assertEqual(parse_id(session, "session").version, 7)
        self.assertEqual(parse_id(run, "run").version, 7)
        self.assertTrue(typed_id("difference", uuid7()).startswith("difference_"))
        self.assertNotEqual(run, new_run_id())
        for bad in (
            session,
            str(uuid7()),
            "run_" + str(uuid4()),
            vehicle_id(42, 0),
            None,
        ):
            with self.assertRaises(ValueError):
                parse_id(bad, "run")
