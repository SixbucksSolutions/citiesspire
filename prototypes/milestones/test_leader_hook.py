"""Injected leader indexes observe every in-flight simulation mutation."""

import unittest
from dataclasses import replace

from choice_flow import MODES, PythonLookup, ahead
from choice_study import Study


class ShadowLookup:
    """Independent snapshots detect missing mutation notifications at query time."""

    def __init__(self):
        self.shadow = {}
        self.queries = 0
        self.reservations = 0
        self.moves = 0
        self.departures = 0
        self.steps = []

    def begin_step(self, step, cars):
        self.steps.append(step)
        self.shadow = {c.trip["slot"]: replace(c) for c in cars}

    def update(self, body):
        old = self.shadow[body.trip["slot"]]
        self.reservations += old.target is None and body.target is not None
        self.moves += old.x != body.x
        self.shadow[body.trip["slot"]] = replace(body)

    def remove(self, body):
        del self.shadow[body.trip["slot"]]
        self.departures += 1

    def find(self, body, cars, lane):
        self.queries += 1
        actual = {c.trip["slot"]: c for c in cars}
        live = {slot: (c.x, c.lanes) for slot, c in actual.items()}
        indexed = {slot: (c.x, c.lanes) for slot, c in self.shadow.items()}
        if live != indexed:
            raise AssertionError("Index is stale at a real leader query")
        slot = body.trip["slot"]
        leader = ahead(self.shadow[slot], list(self.shadow.values()), lane)
        return None if leader is None else actual[leader.trip["slot"]]


class LeaderHookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = Study(42)

    def test_python_lookup_preserves_full_canonical_bytes(self):
        modes = []

        def factory(mode):
            modes.append(mode)
            return PythonLookup()

        study = Study(42, lookup_factory=factory)
        self.assertEqual(modes, list(MODES))
        self.assertEqual(list(self.reference.turns()), list(study.turns()))

    def test_shadow_index_is_fresh_for_every_real_query(self):
        indexes = {}

        def factory(mode):
            indexes[mode] = ShadowLookup()
            return indexes[mode]

        study = Study(42, lookup_factory=factory)
        self.assertEqual(list(self.reference.turns()), list(study.turns()))
        for mode, index in indexes.items():
            with self.subTest(mode=mode):
                self.assertGreater(index.queries, 0)
                self.assertGreater(index.reservations, 0)
                self.assertGreater(index.moves, 0)
                self.assertEqual(index.departures, len(study.trials[mode].requests))
                self.assertEqual(index.shadow, {})
                self.assertEqual(index.steps, list(range(study.trials[mode].end + 1)))


if __name__ == "__main__":
    unittest.main()
