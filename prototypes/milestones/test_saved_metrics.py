"""JSON checkpoint continuation for metrics and milestone consumers."""

import json
import unittest

from demo import STOCK
from milestones import MilestoneSystem
from motion import STEPS, Body, Sample
from road_metrics import TrafficStats
from roads import Connectivity
from turn import Vehicle


def roundtrip(value):
    return json.loads(json.dumps(value, allow_nan=False))


class SavedMetricsTests(unittest.TestCase):
    def test_metrics_continuation_pending_finished_and_speed_expiration(self):
        original = TrafficStats(42)
        active = Vehicle.seeded(42, 0, "us101", "car")
        finished = Vehicle.seeded(42, 1, "us101", "car")
        for tick in range(1, 4):
            frame = Sample(
                {active.id: ("us101", Body(active, 30, tick))},
                2,
                (finished,),
            )
            original.record(
                tick, [frame] * (STEPS + 1), [active.id] if tick == 1 else []
            )
        saved = roundtrip(original.export_state())
        restored = TrafficStats(42)
        restored.restore_state(saved)
        self.assertEqual(restored.current, original.current)
        self.assertEqual(restored.demand, original.demand)
        self.assertEqual(restored.current_tick, 3)
        for tick in range(4, 12):
            frame = Sample({}, 0, (active, finished))
            frames = [frame] * (STEPS + 1)
            self.assertEqual(
                original.record(tick, frames, []), restored.record(tick, frames, [])
            )
            self.assertEqual(original.export_state(), restored.export_state())
        self.assertEqual(restored.current.completed, 2)
        self.assertEqual(restored.current.roads["us101"].completed, 1)

    def test_initial_metrics_and_empty_map_roundtrip(self):
        original, restored = TrafficStats(42), TrafficStats(42)
        restored.restore_state(roundtrip(original.export_state()))
        self.assertEqual(restored.current, original.current)
        self.assertEqual(original.record(1, [], []), restored.record(1, [], []))

    def test_metrics_reject_unknown_fields_roads_version_and_incomplete_window(self):
        stats = TrafficStats(42)
        before = stats.export_state()
        for field, value in (
            ("version", 2),
            ("unknown", 1),
            ("wait", {"unknown": 0}),
            ("tick", 1),
        ):
            with self.subTest(field=field):
                saved = roundtrip(before)
                saved[field] = value
                with self.assertRaises(ValueError):
                    stats.restore_state(saved)
                self.assertEqual(stats.export_state(), before)

    def test_milestone_pending_facts_subscriptions_and_next_check(self):
        original, restored = MilestoneSystem([STOCK]), MilestoneSystem([STOCK])
        roads = Connectivity(("a", "b"), (("a", "b", "freeway"), ("b", "a", "freeway")))
        for system in (original, restored):
            system.roads_changed(roads)
        original.population_changed(10000)
        original.advance(5)
        original.population_changed(1)
        original.export_completed()
        original.project_completed("checkpoint-test")
        restored.restore_state(roundtrip(original.export_state()))
        self.assertIs(restored._facts["roads"], roads)
        self.assertEqual(restored.advance(9), original.advance(9))
        for tick in (10, 15, 20):
            a, b = original.advance(tick), restored.advance(tick)
            assert a is not None and b is not None
            self.assertEqual(a.checked, b.checked)
            self.assertEqual(
                [rule.id for rule in a.unlocked], [rule.id for rule in b.unlocked]
            )
            self.assertEqual(original.export_state(), restored.export_state())

    def test_milestone_reject_unknown_rule_topic_version_and_counter(self):
        system = MilestoneSystem([STOCK])
        before = system.export_state()
        invalid = []
        for field, value in (
            ("version", 2),
            ("unknown", 1),
            ("rules", ["unknown"]),
            ("changed", ["unknown"]),
            ("counters", {"unknown": 0}),
        ):
            saved = roundtrip(before)
            saved[field] = value
            invalid.append(saved)
        saved = roundtrip(before)
        saved["watchers"]["population"] = ["unknown"]
        invalid.append(saved)
        for saved in invalid:
            with self.assertRaises(ValueError):
                system.restore_state(saved)
            self.assertEqual(system.export_state(), before)


if __name__ == "__main__":
    unittest.main()
