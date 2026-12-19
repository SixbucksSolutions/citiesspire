"""Access previews, movement and finite storage agree on matched demand."""

import unittest
from copy import deepcopy
from dataclasses import replace
from itertools import pairwise
from random import Random

import path_flow
from street_catalog import load
from street_flow import Trial, _planner, demand, network, plan


class FlowTests(unittest.TestCase):
    def test_isolated_direction_and_lane_restriction(self):
        wide = load("wide")
        street = replace(
            wide,
            parts=tuple(
                replace(part, access="local") if part.key == "ba" else part
                for part in wide.parts
            ),
        )
        request = dict(demand(42)[2], kind="truck", local=False)
        self.assertIn("ba2", plan(street, request, False) or ())
        self.assertNotIn("ba", plan(street, request, False) or ())
        restricted = replace(
            street,
            parts=tuple(
                replace(part, access="local") if part.key == "ba2" else part
                for part in street.parts
            ),
        )
        self.assertIsNone(plan(restricted, request, False))
        self.assertIn("ba_bypass", plan(restricted, request) or ())
        eastbound = dict(request, entry="w_in", exit="e_out")
        self.assertIsNotNone(plan(restricted, eastbound, False))

    def test_base_reproduces_original(self):
        original = path_flow.Trial(42)
        candidate = Trial(42, load("base"))
        self.assertEqual(original.frames, candidate.frames)
        self.assertEqual(original.outcomes, candidate.outcomes)
        for request, enriched in zip(path_flow.demand(42), demand(42), strict=True):
            self.assertEqual(
                request, {k: v for k, v in enriched.items() if k != "local"}
            )

    def test_local_access_actual_and_preview(self):
        street = load("local")
        for bypass in (True, False):
            trial = Trial(42, street, bypass=bypass)
            for request in trial.requests:
                outcome = trial.outcomes[request["slot"]]
                self.assertEqual(
                    list(plan(street, request, bypass) or ()), outcome["planned"]
                )
                if request["kind"] == "truck" and not request["local"]:
                    self.assertFalse({"ab", "ba"}.intersection(outcome["path"]))
                self.assertEqual(
                    any(k.endswith("_bypass") for k in outcome["path"]),
                    outcome["detour"],
                )
            for slot in (6, 10):
                self.assertTrue(trial.requests[slot]["local"])
                self.assertEqual("completed", trial.outcomes[slot]["status"])
                self.assertIn("ba", trial.outcomes[slot]["path"])
            if not bypass:
                self.assertGreater(trial.frames[-1]["counts"]["unserved"], 0)

    def test_lane_storage_and_stable_assignment(self):
        street = load("wide")
        trial = Trial(42, street)
        used = {key for outcome in trial.outcomes.values() for key in outcome["path"]}
        self.assertTrue({"ab", "ba", "ab2", "ba2"}.issubset(used))
        for frame in trial.frames:
            for key, link in trial.network.links.items():
                occupants = [
                    v
                    for v in frame["vehicles"]
                    if v["link"] == key and not v["crossing"]
                ]
                reserved = [
                    v for v in frame["vehicles"] if v["next"] == key and v["crossing"]
                ]
                self.assertLessEqual(len(occupants) + len(reserved), link.capacity)
                progress = sorted(v["progress"] for v in occupants)
                for left, right in pairwise(progress):
                    self.assertGreaterEqual(right - left + 1e-9, 1 / link.capacity)
        requests = deepcopy(trial.requests)
        Random(99).shuffle(requests)

        def routing(request, entry, exit_key, history):
            return _planner(street, request, True).route(
                entry, exit_key, history=history
            )

        shuffled = Trial.__new__(Trial)
        path_flow.Trial.__init__(
            shuffled,
            42,
            network=network(street),
            requests=requests,
            routing_hook=routing,
        )
        self.assertEqual(trial.frames, shuffled.frames)
        self.assertEqual(trial.outcomes, shuffled.outcomes)


if __name__ == "__main__":
    unittest.main()
