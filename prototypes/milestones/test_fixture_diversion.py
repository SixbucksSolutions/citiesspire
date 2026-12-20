"""Independent accepted replay vectors for the portable diversion inputs."""

import hashlib
import json
import unittest
from copy import deepcopy
from pathlib import Path

from fixture_diversion import change, make, run, validate
from incident import inline
from replay import Replay, first_change
from replay_inputs import suite
from sim_identity import json_bytes
from traffic import RUN_LENGTH
from traffic_checkpoint import commit


class DiversionFixtureTests(unittest.TestCase):
    def test_accepted_early_and_late_streams(self):
        spec = json.loads(Path(__file__).with_name("port_contract_v2.json").read_text())
        early = make("diversion", 42)
        late = deepcopy(early)
        change("diversion", late)
        streams = []
        for body, case, golden in zip(
            (early, late), suite(42)[2:], spec["cases"][2:], strict=True
        ):
            reference = Replay(case, inline)
            expected = [commit(reference) for _ in range(RUN_LENGTH)]
            actual = list(run("diversion", 42, body))
            self.assertEqual(actual, expected)
            self.assertEqual(list(run("diversion", 42, body)), actual)
            self.assertEqual(
                hashlib.sha256(b"".join(actual)).hexdigest(), golden["sha256"]
            )
            streams.append(actual)
        index = next(
            i for i, pair in enumerate(zip(*streams, strict=True)) if pair[0] != pair[1]
        )
        self.assertEqual(index + 1, 29)
        difference = first_change(*(json.loads(rows[index]) for rows in streams))
        self.assertEqual(difference["field"], "choice.report")
        self.assertEqual(json.loads(streams[0][29])["choice"]["route"], "surface")
        self.assertEqual(json.loads(streams[1][29])["choice"]["route"], "freeway")
        self.assertEqual(early["inputs"]["commands"][3]["after_tick"], 28)

    def test_strict_inputs_and_portable_size(self):
        body = make("diversion", 42)
        self.assertLess(len(json_bytes(body)), 256 * 1024)
        validate("diversion", 42, body)
        for key, value in (("model", "unknown"), ("turns", True), ("extra", 1)):
            broken = deepcopy(body)
            broken["inputs"][key] = value
            with self.assertRaises(ValueError):
                validate("diversion", 42, broken)
        for value in (True, 29, "28"):
            broken = deepcopy(body)
            broken["inputs"]["commands"][3]["after_tick"] = value
            with self.assertRaises(ValueError):
                validate("diversion", 42, broken)
        broken = deepcopy(body)
        broken["creation"]["requests"][0]["id"] = "vehicle_wrong"
        with self.assertRaises(ValueError):
            validate("diversion", 42, broken)


if __name__ == "__main__":
    unittest.main()
