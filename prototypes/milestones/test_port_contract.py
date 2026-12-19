"""Versioned reference vectors plus exact comparisons at byte block boundaries."""

import hashlib
import io
import json
import re
import unittest
from pathlib import Path

from compare_turns import BLOCK_SIZE, compare_streams
from incident import inline
from population_fixture import generate
from replay import Replay
from replay_inputs import suite
from sim_identity import entity_id
from traffic_checkpoint import commit


class PortContractTests(unittest.TestCase):
    def test_frozen_entity_and_turn_vectors(self):
        spec = json.loads(Path(__file__).with_name("port_contract_v2.json").read_text())
        old = json.loads(Path(__file__).with_name("port_contract_v1.json").read_text())
        for row, legacy in zip(spec["entities"], old["entities"], strict=True):
            self.assertEqual(row["id"], row["type"] + "_" + legacy["id"])
            key = row["key"]
            if isinstance(key, list):
                key = tuple(key)
            self.assertEqual(
                entity_id(spec["seed"], row["type"], key, world=spec["world"]),
                row["id"],
            )
        for expected, previous, case in zip(
            spec["cases"], old["cases"], suite(spec["seed"]), strict=True
        ):
            self.assertEqual(expected["scenario"], case.scenario)
            self.assertEqual(
                expected["commands"], [list(pair) for pair in case.commands]
            )
            engine = Replay(case, inline)
            digest = hashlib.sha256()
            previous_digest = hashlib.sha256()
            length = 0
            previous_length = 0
            for tick in range(1, spec["turns"] + 1):
                line = commit(engine)
                row = json.loads(line)
                self.assertEqual(row["schema"], spec["schema"])
                self.assertEqual(row["tick"], tick)
                self.assertEqual(len(row["steps"]), spec["steps_per_turn"])
                digest.update(line)
                length += len(line)
                # Compare the old frozen bytes too. Only IDs and the schema changed.
                bare = re.sub(rb'"(?:vehicle|segment)_(?=[0-9a-f-]{36}")', b'"', line)
                bare = bare.replace(spec["schema"].encode(), old["schema"].encode())
                previous_digest.update(bare)
                previous_length += len(bare)
            self.assertEqual(length, expected["bytes"])
            self.assertEqual(digest.hexdigest(), expected["sha256"])
            self.assertEqual(previous_length, previous["bytes"])
            self.assertEqual(previous_digest.hexdigest(), previous["sha256"])

    def test_population_batches_and_wide_row(self):
        reference = b"".join(generate(2397))
        reversed_order = b"".join(generate(2397, reverse=True))
        self.assertEqual(
            len({v["id"] for v in json.loads(reference)["entities"]}), 2397
        )
        self.assertGreater(len(reference), 3 * BLOCK_SIZE)
        match = compare_streams(io.BytesIO(reference), io.BytesIO(reversed_order))
        self.assertEqual(match, {"identical": True, "rows": 1, "bytes": len(reference)})
        prefix = b'{"tick":6}\n'
        for offset in (BLOCK_SIZE - 1, BLOCK_SIZE, BLOCK_SIZE + 1, len(reference) - 1):
            candidate = reference[:offset] + b"!" + reference[offset + 1 :]
            diff = compare_streams(
                io.BytesIO(prefix + reference), io.BytesIO(prefix + candidate)
            )
            self.assertFalse(diff["identical"])
            self.assertEqual(diff["first_row"], 2)
            self.assertEqual(diff["byte_in_row"], offset)
            self.assertEqual(diff["byte_in_file"], len(prefix) + offset)

    def test_exact_bytes_not_parsed_object_equality(self):
        for raw in (b"", b"{}"):
            with self.assertRaises(ValueError):
                compare_streams(io.BytesIO(raw), io.BytesIO(raw))
        for variant in (b"{}\r\n", b"{}\n{}\n", b"{ }\n", b"{}"):
            diff = compare_streams(io.BytesIO(b"{}\n"), io.BytesIO(variant))
            self.assertFalse(diff["identical"])
            self.assertEqual(diff["first_row"], 2 if variant.startswith(b"{}\n") else 1)
